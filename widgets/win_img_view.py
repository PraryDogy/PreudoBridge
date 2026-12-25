import gc
import os
import traceback
from collections import OrderedDict
from multiprocessing import shared_memory
from queue import Empty

import numpy as np
from PyQt6 import sip
from PyQt6.QtCore import (QEvent, QObject, QPointF, QSize, Qt, QTimer,
                          pyqtSignal)
from PyQt6.QtGui import (QContextMenuEvent, QCursor, QImage, QKeyEvent,
                         QMouseEvent, QPainter, QPixmap, QResizeEvent,
                         QTransform)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QGraphicsOpacityEffect,
                             QGraphicsPixmapItem, QGraphicsScene,
                             QGraphicsView, QLabel, QVBoxLayout)

from cfg import Static
from system.items import DataItem, ImgViewItem
from system.multiprocess import ProcessWorker, ReadImg, ReadImgItem
from system.tasks import URunnable, UThreadPool

from ._base_widgets import BaseSignals, UMainWidget, UMenu
from .actions import Actions, Menus


CACHE_MAX_ITEMS = 10
CACHE_MAX_BYTES = 512 * 1024 * 1024   # подберите под память машины


class ImgWid(QGraphicsView):
    mouse_moved = pyqtSignal()

    def __init__(self, pixmap: QPixmap = None):
        super().__init__()

        self.setMouseTracking(True)
        self.setStyleSheet("background: black")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.scene_ = QGraphicsScene()
        self.setScene(self.scene_)

        self.pixmap_item: QGraphicsPixmapItem = None
        self._last_mouse_pos: QPointF = None
        self.is_zoomed = False

        if pixmap:
            self.pixmap_item = QGraphicsPixmapItem(pixmap)
            self.scene_.addItem(self.pixmap_item)
            self.resetTransform()

    def set_pixmap(self, pixmap: QPixmap):
        """Меняет картинку у существующей сцены: без пересоздания QGraphicsView."""
        if self.pixmap_item is None:
            self.pixmap_item = QGraphicsPixmapItem(pixmap)
            self.scene_.addItem(self.pixmap_item)
        else:
            self.pixmap_item.setPixmap(pixmap)
        self.scene_.setSceneRect(self.pixmap_item.boundingRect())
        self.zoom_fit()
        self.horizontalScrollBar().setValue(0)
        self.verticalScrollBar().setValue(0)

    def zoom_in(self):
        # при интерактивном зуме сглаживание выключено, чтобы не тормозить
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        self.scale(1.1, 1.1)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.is_zoomed = True

    def zoom_out(self):
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        self.scale(0.9, 0.9)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.is_zoomed = True

    def zoom_fit(self):
        if self.pixmap_item:
            self.resetTransform()
            # в режиме «вписать» сглаживание включаем: качество важнее при даунскейле
            self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            self.fitInView(self.pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
            self.is_zoomed = False
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def get_pixmap(self) -> QPixmap | None:
        if self.pixmap_item:
            return self.pixmap_item.pixmap()
        return None

    # ---------------------- Drag через мышь ----------------------
    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self._last_mouse_pos = event.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        self.mouse_moved.emit()
        if self._last_mouse_pos and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.pos() - self._last_mouse_pos
            self._last_mouse_pos = event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self.is_zoomed:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self._last_mouse_pos = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        # стрелки обрабатывает окно просмотрщика
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            event.ignore()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.pixmap_item:
            self.fitInView(self.pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)


def _release_shm(item: ReadImgItem):
    """Удаляет shared memory, которую процесс создал, но которую мы не забрали."""
    try:
        shm = shared_memory.SharedMemory(name=item.shm_name)
        shm.close()
        shm.unlink()
    except FileNotFoundError:
        pass


class ReapTask(URunnable):
    """Гасит процесс и освобождает shared memory в фоне, не блокируя GUI."""

    def __init__(self, worker: ProcessWorker):
        super().__init__()
        self.worker = worker

    def task(self):
        try:
            self.worker.process.terminate()
            # забираем результат, который успел попасть в очередь
            while True:
                try:
                    _release_shm(self.worker.queue.get(timeout=0.05))
                except Empty:
                    break
        except Exception:
            print("reap error:\n", traceback.format_exc())
        self.worker.terminate_join()


class ShmToQImageTask(URunnable):
    """Копирует массив из shared memory в QImage в фоне и освобождает shm."""

    class Sigs(QObject):
        ready = pyqtSignal(int, str, QImage)

    def __init__(self, req: int, src: str, item: ReadImgItem):
        super().__init__()
        self.sigs = ShmToQImageTask.Sigs()
        self.req = req
        self.src = src
        self.item = item

    def task(self):
        shm = None
        arr = None
        try:
            shm = shared_memory.SharedMemory(name=self.item.shm_name)
            arr = np.ndarray(self.item.shape, dtype=np.dtype(self.item.dtype), buffer=shm.buf)
            h, w = arr.shape[:2]
            c = arr.shape[2] if arr.ndim == 3 else 1
            fmt = {
                1: QImage.Format.Format_Grayscale8,
                3: QImage.Format.Format_RGB888,
                4: QImage.Format.Format_RGBA8888,
            }[c]
            # QImage смотрит на память shm без копии, сразу делаем отвязанную копию
            ptr = sip.voidptr(arr.ctypes.data, arr.nbytes)
            qimg = QImage(ptr, w, h, arr.strides[0], fmt).copy()
            self.sigs.ready.emit(self.req, self.src, qimg)
        except Exception:
            print("full image copy error:\n", traceback.format_exc())
        finally:
            # view должен быть отпущен до close, иначе shm не закроется
            arr = None
            if shm is not None:
                shm.close()
                shm.unlink()


class CustomSvg(QSvgWidget):
    clicked = pyqtSignal()
    svg_size = 50

    def __init__(self):
        super().__init__()
        self.setStyleSheet(
            """
                background: transparent;
            """
        )

    def load(self, file_path: str):
        super().load(file_path)
        renderer = self.renderer()
        if renderer and renderer.isValid():
            orig_size = renderer.defaultSize()
            aspect_ratio = orig_size.width() / orig_size.height()
            calculated_width = int(self.svg_size * aspect_ratio)
            self.setFixedSize(calculated_width, self.svg_size)

    def mouseReleaseEvent(self, a0: QMouseEvent):
        if a0.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        return super().mouseReleaseEvent(a0)


class ZoomWidget(CustomSvg):
    zoom_close = pyqtSignal()
    zoom_in = pyqtSignal()
    zoom_out = pyqtSignal()
    zoom_fit = pyqtSignal()
    icon_path = os.path.join(Static.internal_images_dir, "zoom.svg")

    def __init__(self):
        super().__init__()
        self.load(self.icon_path)
        self.zone_width = self.width() / 4
        self.start_pos = None
        self.is_move = False

    def mousePressEvent(self, e: QMouseEvent):
        self.start_pos = e.pos()
        self.is_move = False
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent):
        if not self.start_pos:
            return
        dx = e.pos().x() - self.start_pos.x()
        if abs(dx) > 30:  # горизонтальное движение
            self.is_move = True
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            if dx > 0:
                self.zoom_in.emit()
            else:
                self.zoom_out.emit()
            self.start_pos = e.pos()
        super().mouseMoveEvent(e)


    def mouseReleaseEvent(self, a0: QMouseEvent):
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if self.is_move:
            self.is_move = False
            return  # не считаем клик, если двигали мышь

        zone_index = int(a0.pos().x() // self.zone_width)
        if zone_index == 0:
            self.zoom_out.emit()
        elif zone_index == 1:
            self.zoom_in.emit()
        elif zone_index == 2:
            self.zoom_fit.emit()
        else:
            self.zoom_close.emit()
        return super().mouseReleaseEvent(a0)


class PrevButton(CustomSvg):
    icon_path = os.path.join(Static.internal_images_dir, "prev.svg")

    def __init__(self) -> None:
        super().__init__()
        self.load(self.icon_path)


class NextButton(CustomSvg):
    icon_path = os.path.join(Static.internal_images_dir, "next.svg")

    def __init__(self) -> None:
        super().__init__()
        self.load(self.icon_path)


class WinImgView(UMainWidget):
    POLL_MS = 100   # процесс не даёт сигнала о готовности, поэтому опрашиваем очередь
    object_name = "win_img_view"
    loading_text = "Загрузка"
    error_text = "Ошибка чтения изображения."
    min_w, min_h = 400, 300
    ww, hh = 0, 0
    xx, yy = 0, 0

    move_to_wid = pyqtSignal(DataItem)
    closed = pyqtSignal()

    def __init__(self, item: ImgViewItem):
        super().__init__()
        self.setMinimumSize(QSize(self.min_w, self.min_h))
        self.setObjectName(self.object_name)
        self.setStyleSheet(
            f"""#{self.object_name} {{background: black}}"""
        )
        
        self.base_signals = BaseSignals()
        self.read_img_task = None
        # кэш полноразмерных pixmap: LRU с лимитом по количеству и по памяти
        self.url_to_pixmap: OrderedDict[str, QPixmap] = OrderedDict()
        self._cache_total = 0
        # номер запроса: результаты устаревших запросов отбрасываются
        self._req_id = 0
        self._shown_req = -1
        self.read_img_timer = QTimer(self)
        self.read_img_timer.setSingleShot(True)
        self.read_img_timer.timeout.connect(self._poll_full)
        self.is_selection = item.is_selection
        self.url_to_data_item: dict[str, DataItem] = item.url_to_data_item
        self.urls: list = list(self.url_to_data_item.keys())
        self.current_url = item.current_url
        self.current_data_item = self.url_to_data_item[self.current_url]

        self.mouse_move_timer = QTimer(self)
        self.mouse_move_timer.setSingleShot(True)
        self.mouse_move_timer.timeout.connect(self.hide_btns)

        self.central_layout.setContentsMargins(0, 0, 0, 0)

        self.img_wid = ImgWid(QPixmap())
        self.img_wid.mouse_moved.connect(self.show_btns)
        self.central_layout.addWidget(self.img_wid)

        self.prev_btn = PrevButton()
        self.prev_btn.setParent(self)
        self.prev_btn.clicked.connect(lambda: self.switch_img(-1))

        self.next_btn = NextButton()
        self.next_btn.setParent(self)
        self.next_btn.clicked.connect(lambda: self.switch_img(1))

        self.zoom_btns = ZoomWidget()
        self.zoom_btns.setParent(self)
        self.zoom_btns.zoom_in.connect(lambda: self.zoom_cmd("in"))
        self.zoom_btns.zoom_out.connect(lambda: self.zoom_cmd("out"))
        self.zoom_btns.zoom_fit.connect(lambda: self.zoom_cmd("fit"))
        self.zoom_btns.zoom_close.connect(self.deleteLater)

        self.text_label = QLabel(self)
        self.text_label.setStyleSheet("background: black;")
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.first_load()

# SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM SYSTEM

    def first_load(self):
        self.load_thumbnail()

    def zoom_cmd(self, flag: str):
        actions = {
            "in": self.img_wid.zoom_in,
            "out": self.img_wid.zoom_out,
            "fit": self.img_wid.zoom_fit,
        }
        actions[flag]()

    def set_title(self):
        text_ = os.path.basename(self.current_url)
        self.setWindowTitle(text_)

    def load_thumbnail(self):
        """Показывает текущий файл: из кэша сразу, иначе текст «Загрузка», затем полное изображение."""
        self.set_title()
        self._req_id += 1
        req = self._req_id
        self._stop_full_load()

        cached = self._cache_get(self.current_url)
        if cached is not None:
            self.restart_img_wid(cached)
            self._shown_req = req
            return

        self.show_text_label(f"{os.path.basename(self.current_url)}\n{self.loading_text}")
        self._start_full_load()

    def show_text_label(self, text: str):
        self.text_label.setText(text)
        self.text_label.raise_()  # поверх остальных
        self.text_label.show()

    def restart_img_wid(self, pixmap: QPixmap):
        self.text_label.hide()
        self.img_wid.set_pixmap(pixmap)
        for i in (self.prev_btn, self.next_btn, self.zoom_btns):
            i.raise_()

    def _start_full_load(self):
        self.read_img_task = ProcessWorker(
            target=ReadImg.start,
            args=(self.current_url, True, ),
        )
        self.read_img_task.start()
        self.read_img_timer.start(self.POLL_MS)

    def _stop_full_load(self):
        self.read_img_timer.stop()
        task = self.read_img_task
        if task is None:
            return
        self.read_img_task = None
        UThreadPool.start(ReapTask(task))

    def _poll_full(self):
        self.read_img_timer.stop()
        task = self.read_img_task
        if task is None:
            return

        if not task.queue.empty():
            self._take_full_array(task.queue.get())
            self._stop_full_load()   # задача выполнена, процесс больше не нужен
            return

        if not task.is_alive():
            self._stop_full_load()   # процесс завершился без результата
        else:
            self.read_img_timer.start(self.POLL_MS)

    def _take_full_array(self, item: ReadImgItem):
        if item.src != self.current_url:
            _release_shm(item)   # чужой результат: только освобождаем shm
            return
        task = ShmToQImageTask(self._req_id, item.src, item)
        task.sigs.ready.connect(self._on_full_ready)
        UThreadPool.start(task)

    def _on_full_ready(self, req: int, src: str, qimg: QImage):
        if req != self._req_id:
            return
        pixmap = QPixmap.fromImage(qimg)
        self._cache_put(src, pixmap)
        self._shown_req = req
        self.restart_img_wid(pixmap)

    def _cache_get(self, src: str) -> QPixmap | None:
        pixmap = self.url_to_pixmap.get(src)
        if pixmap is not None:
            self.url_to_pixmap.move_to_end(src)   # недавно использованный — в конец
        return pixmap

    @staticmethod
    def _pix_bytes(pixmap: QPixmap) -> int:
        # 4 байта на пиксель: оценка для лимита, не точный размер
        return pixmap.width() * pixmap.height() * 4

    def _cache_put(self, src: str, pixmap: QPixmap):
        old = self.url_to_pixmap.pop(src, None)
        if old is not None:
            self._cache_total -= self._pix_bytes(old)
        self.url_to_pixmap[src] = pixmap
        self._cache_total += self._pix_bytes(pixmap)
        self._cache_evict(keep=src)

    def _cache_evict(self, keep: str):
        # вытесняем самый давний, но текущий файл не трогаем
        while len(self.url_to_pixmap) > CACHE_MAX_ITEMS or self._cache_total > CACHE_MAX_BYTES:
            victim = next((k for k in self.url_to_pixmap if k != keep), None)
            if victim is None:
                break
            self._cache_total -= self._pix_bytes(self.url_to_pixmap.pop(victim))

    def rotate_image(self, value: int):
        pixmap = self.img_wid.get_pixmap()
        if pixmap is None:
            return
        rotated = pixmap.transformed(QTransform().rotate(value))
        self.restart_img_wid(rotated)

# GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI GUI

    def hide_btns(self):
        btns = (self.prev_btn, self.next_btn, self.zoom_btns)
        widget_under_cursor = QApplication.widgetAt(QCursor.pos())
        if isinstance(widget_under_cursor, QSvgWidget):
            return
        for i in btns:
            i.hide()

    def switch_img(self, offset: int):
        if self.current_url in self.urls:
            current_index = self.urls.index(self.current_url)
        else:
            current_index = 0
        total_images = len(self.urls)
        new_index = (current_index + offset) % total_images
        self.current_url = self.urls[new_index]
        try:
            self.current_data_item = self.url_to_data_item[self.current_url]
            if not self.is_selection:
                self.move_to_wid.emit(self.current_data_item)
            self.load_thumbnail()
        except Exception as e:
            print("widgets ImgViewWin error", e)

    def show_btns(self):
        self.mouse_move_timer.stop()
        btn = (self.prev_btn, self.next_btn, self.zoom_btns)
        for i in btn:
            i.show()
        self.mouse_move_timer.start(2000)


# EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS EVENTS 

    def keyPressEvent(self, ev: QKeyEvent | None) -> None:
        if ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if ev.key() == Qt.Key.Key_I:
                self.base_signals.info.emit([self.current_url, ])

            elif ev.key() == Qt.Key.Key_0:
                self.img_wid.zoom_fit()

            elif ev.key() == Qt.Key.Key_Equal:
                self.img_wid.zoom_in()

            elif ev.key() == Qt.Key.Key_Minus:
                self.img_wid.zoom_out()

            elif ev.key() == Qt.Key.Key_Left:
                self.rotate_image(-90)

            elif ev.key() == Qt.Key.Key_Right:
                self.rotate_image(90)

        else:
            if ev.key() == Qt.Key.Key_Left:
                self.switch_img(-1)

            elif ev.key() == Qt.Key.Key_Right:
                self.switch_img(1)

            elif ev.key() == Qt.Key.Key_Escape:
                if self.isFullScreen():
                    self.showNormal()
                    self.raise_()
                else:
                    self.deleteLater()
            elif ev.key() == Qt.Key.Key_Space:
                self.deleteLater()

        # return super().keyPressEvent(ev)

    def resizeEvent(self, a0: QResizeEvent | None) -> None:
        # у нас отложенная инициация дочерних виджетов, поэтому при инициации
        # окна вылезет ошибка аттрибута
        try:
            vertical_center = a0.size().height() // 2 - self.next_btn.height() // 2
        except AttributeError:
            return

        right_window_side = a0.size().width() - self.next_btn.width()
        self.prev_btn.move(30, vertical_center)
        self.next_btn.move(right_window_side - 30, vertical_center)

        horizontal_center = a0.size().width() // 2 - self.zoom_btns.width() // 2
        bottom_window_side = a0.size().height() - self.zoom_btns.height()
        self.zoom_btns.move(horizontal_center, bottom_window_side - 30)

        self.text_label.resize(self.size())
        self.setFocus()

        return super().resizeEvent(a0)

    def leaveEvent(self, a0: QEvent | None) -> None:
        self.hide_btns()

    def on_closed(self):
        WinImgView.ww = self.size().width()
        WinImgView.hh = self.size().height()
        WinImgView.xx = self.x()
        WinImgView.yy = self.y()
        self._stop_full_load()
        self.url_to_pixmap.clear()
        self._cache_total = 0
        gc.collect()
        self.closed.emit()

    def deleteLater(self):
        self.on_closed()
        return super().deleteLater()

    def closeEvent(self, a0):
        self.on_closed()
        return super().closeEvent(a0)

    def contextMenuEvent(self, a0: QContextMenuEvent | None) -> None:
        urls = [self.current_url, ]
        self.context_menu = UMenu()
        self.context_actions = Actions(self.context_menu)
        self.context_menus = Menus(self.context_menu)
        self.context_menu.add_menu(
            menu=self.context_menus.open_in_app_menu,
            callback=lambda app_path: self.base_signals.open_in_app.emit((urls, app_path))
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.win_info,
            callback=lambda: self.base_signals.info.emit(urls)
        )
        self.context_menu.add_action(
            action=self.context_actions.reveal,
            callback=lambda: self.base_signals.reveal_urls.emit(urls)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.copy_path,
            callback=lambda: self.base_signals.copy_urls.emit(urls)
        )
        self.context_menu.add_action(
            action=self.context_actions.copy_name,
            callback=lambda: self.base_signals.copy_names.emit(urls)
        )
        self.context_menu.addSeparator()
        
        self.context_menu.add_action(
            action=self.context_actions.rotate_cw,
            callback=lambda: self.rotate_image(90)
        )

        self.context_menu.add_action(
            action=self.context_actions.rotate_ccw,
            callback=lambda: self.rotate_image(-90)
        )

        self.context_menu.show_under_mouse()
