import os
from collections import OrderedDict

from PyQt6.QtCore import (QMimeData, QPoint, QRect, QSize, Qt, QTimer, QUrl,
                          pyqtSignal)
from PyQt6.QtGui import (QContextMenuEvent, QCursor, QDrag, QFontMetrics,
                         QImage, QKeyEvent, QMouseEvent, QPixmap)
from PyQt6.QtWidgets import (QApplication, QFrame, QGraphicsOpacityEffect,
                             QGridLayout, QLabel, QRubberBand, QVBoxLayout,
                             QWidget)

from cfg import Dynamic, JsonData, Static
from system.items import (ClipboardItemGlob, DataItem, ImgViewItem,
                          MainWinItem, NameUrlItem, SortItem, TotalCountItem)
from system.shared_utils import ImgUtils, SharedUtils
from system.utils import Utils

from ._base_widgets import BaseSignals, UMenu, UScrollArea
from .actions import Actions, Menus

FONT_SIZE = 11
RGBA_GRAY = "rgba(128, 128, 128, 0.5)"


class ThumbBaseLabel(QLabel):
    def __init__(self, opacity_percent: int = 100):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Эффект создается один раз для предотвращения утечек памяти
        self._opacity_effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacity_effect)
        self.set_opacity(opacity_percent)

    def get_shorten_text(self, text: str, parent_width: int, offset=5):
        metrics = QFontMetrics(self.font())
        return metrics.elidedText(
            text,
            Qt.TextElideMode.ElideMiddle,
            max(0, parent_width - offset)
        )

    def set_opacity(self, percent: int):
        self._opacity_effect.setOpacity(percent / 100)


class ThumbImgWidget(ThumbBaseLabel):
    border_radius = 10
    image_icons: dict[int, QPixmap] = {}
    folder_icons: dict[int, QPixmap] = {}
    disk_icons: dict[int, QPixmap] = {}

    def __init__(self):
        super().__init__()
        self.setContentsMargins(0, 0, 0, 0)
        self.set_no_frame_style()

    @classmethod
    def create_icons(cls):
        images = Static.internal_images_dir
        folder_icon = QImage(os.path.join(images, "folder.png"))
        image_icon = QImage(os.path.join(images, "image.png"))
        disk_icon = QImage(os.path.join(images, "disk.png"))
        for i in Static.thumb_widget_pixmap_size:
            resized_folder = Utils.scaled(folder_icon, i)
            resized_image = Utils.scaled(image_icon, i)
            resized_disk = Utils.scaled(disk_icon, i)
            cls.folder_icons[i] = QPixmap.fromImage(resized_folder)
            cls.image_icons[i] = QPixmap.fromImage(resized_image)
            cls.disk_icons[i] = QPixmap.fromImage(resized_disk)

    def set_framed_style(self):
        self.setStyleSheet(
            f"""
                background: {RGBA_GRAY};
                border-radius: {self.border_radius}px;
            """
        )

    def set_no_frame_style(self):
        self.setStyleSheet(
            f"""
                background: transparent;
                border-radius: {self.border_radius}px;
            """
        )


class WhiteTextWid(ThumbBaseLabel):
    border_radius = 5

    def __init__(self):
        super().__init__()
        self.set_no_frame_style()

    def set_text(self, data: DataItem, parent_width: int, offset = 5):
        metrics = QFontMetrics(self.font())
        text = metrics.elidedText(
            data.filename,
            Qt.TextElideMode.ElideMiddle,
            parent_width - offset
        )
        self.setText(text)

    def set_framed_style(self):
        self.setStyleSheet(
            f"""
                color: palette(text);
                background: palette(highlight);
                font-size: {FONT_SIZE}px;
                border-radius: {self.border_radius}px;
                padding: 2px;
            """
        )

    def set_no_frame_style(self):
        self.setStyleSheet(
            f"""
                color: palette(text);
                background: transparent;
                font-size: {FONT_SIZE}px;
                border-radius: {self.border_radius}px;
                padding: 2px;
            """
        )


class BlueTextWid(ThumbBaseLabel):

    def __init__(self, opacity_percent = 40):
        super().__init__(opacity_percent)
        self.setStyleSheet(
            f"""
                font-size: {FONT_SIZE}px;
                color: palette(text);
            """
        )

    def set_text(self, data_item: DataItem, sort_item: SortItem):
        row = ""
        if sort_item.item_type == sort_item.mod:
            row = f"Изм: {SharedUtils.get_f_date(data_item.mod)}"
        elif sort_item.item_type == sort_item.added:
            row = f"Доб: {SharedUtils.get_f_date(data_item.added)}"
        elif sort_item.item_type == sort_item.type_:
            row = f"Тип: {data_item.type_}"
        elif sort_item.item_type == sort_item.size:
            if data_item.type_ == Static.folder_type:
                row = ""
            else:
                row = f"Размер: {SharedUtils.get_f_size(data_item.size)}"
        elif sort_item.item_type == sort_item.filename:
            if data_item.type_ == Static.folder_type:
                row = ""
            else:
                row = (
                    f"Изм: {SharedUtils.get_f_date(data_item.mod)}\n"
                    f"Размер: {SharedUtils.get_f_size(data_item.size)}"
                )
        self.setText(row)


class Thumb(QFrame):
    wid_width = 0
    wid_height = 0
    img_wid_size = 0
    img_wid_pixmap_size = 0

    def __init__(self, data_item: DataItem):
        super().__init__()
        self.data_item = data_item

        self.v_lay = QVBoxLayout(self)
        self.v_lay.setContentsMargins(0, 0, 0, 0)
        self.v_lay.setSpacing(3)
        self.v_lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.img_wid = ThumbImgWidget()
        self.v_lay.addWidget(self.img_wid, alignment=Qt.AlignmentFlag.AlignCenter)

        self.white_text_wid = WhiteTextWid()
        self.v_lay.addWidget(self.white_text_wid, alignment=Qt.AlignmentFlag.AlignCenter)

        self.blue_text_wid = BlueTextWid()
        self.v_lay.addWidget(self.blue_text_wid, alignment=Qt.AlignmentFlag.AlignCenter)

        # self.setStyleSheet("background: red;")

    @classmethod
    def calculate_size(cls):
        ind = Dynamic.current_pixmap_size_index

        Thumb.img_wid_pixmap_size = Static.thumb_widget_pixmap_size[ind]
        Thumb.img_wid_size = Thumb.img_wid_pixmap_size + Static.img_wid_border
        Thumb.wid_width = Thumb.img_wid_size + Static.thumb_widget_extra_w

    def set_common_icon(self):
        if self.data_item.abs_path.endswith(ImgUtils.ext_all):
            icons = ThumbImgWidget.image_icons
        elif (
            self.data_item.abs_path.count(os.sep) == 2
            and
            self.data_item.abs_path.startswith("/Volumes")
        ):
            icons = ThumbImgWidget.disk_icons
        else:
            icons = ThumbImgWidget.folder_icons
        self.img_wid.setPixmap(icons[Thumb.img_wid_pixmap_size])

    def set_pixmap_with_actual_size(self):
        qimage = self.data_item.qimages[Thumb.img_wid_pixmap_size]
        pixmap = QPixmap.fromImage(qimage)
        self.img_wid.setPixmap(pixmap)

    def set_text_and_size(self, sort_item: SortItem):
        # if self.width() == Thumb.wid_width:
            # return

        self.setFixedWidth(Thumb.wid_width)
        self.img_wid.setFixedSize(Thumb.img_wid_size, Thumb.img_wid_size)

        self.white_text_wid.set_text(self.data_item, Thumb.wid_width)
        self.blue_text_wid.set_text(self.data_item, sort_item)

        if self.data_item.qimages:
            self.set_pixmap_with_actual_size()
        else:
            self.set_common_icon()

    def set_frame(self):
        self.data_item.is_selected = True
        self.white_text_wid.set_framed_style()
        self.img_wid.set_framed_style()

    def set_no_frame(self):
        self.data_item.is_selected = False
        self.white_text_wid.set_no_frame_style()
        self.img_wid.set_no_frame_style()

    def pixmap_rect(self) -> QRect:
        """Фактический прямоугольник pixmap в координатах Thumb (картинка центрируется в img_wid)."""
        pm = self.img_wid.pixmap()
        if pm is None or pm.isNull():
            return QRect()
        r = self.img_wid.geometry()
        size = pm.deviceIndependentSize().toSize()
        x = r.x() + (r.width() - size.width()) // 2
        y = r.y() + (r.height() - size.height()) // 2
        return QRect(x, y, size.width(), size.height())

    def is_hit(self, pos: QPoint) -> bool:
        """Клик засчитывается по pixmap и по имени файла, остальная часть карточки не кликабельна."""
        if self.pixmap_rect().contains(pos):
            return True
        return self.white_text_wid.geometry().contains(pos)

    def unload_pixmap(self):
        """Освобождает картинки вне экрана: QImage, массив и pixmap. Иконка остаётся."""
        self.data_item.qimages.clear()
        self.data_item.qimages_loaded = False
        self.data_item._img_array = None
        self.set_common_icon()


class NoItemsLabel(QLabel):
    no_files = "Нет изображений"
    no_filter = "Нет файлов с выбранным рейтингом или фильтром."

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Метка не перехватывает клики, чтобы сетка оставалась кликабельной
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class PixmapPool:
    """
    Держит картинки (QImage в data_item.qimages и pixmap у виджета) только у недавно
    показанных миниатюр. Видимые миниатюры не выгружаются, даже если их больше capacity.
    """

    def __init__(self, capacity: int = 80):
        self.capacity = capacity
        self._lru: OrderedDict = OrderedDict()  # первый элемент — самый давний

    def mark_shown(self, wid, visible: set):
        self._lru.pop(wid, None)
        self._lru[wid] = None
        self.trim(visible)

    def forget(self, wid):
        self._lru.pop(wid, None)

    def sync(self, widgets, visible: set):
        # картинки, которых пул ещё не видел (например, после смены размера), считаем самыми давними
        for w in widgets:
            if w.data_item.qimages and w not in self._lru:
                self._lru[w] = None
                self._lru.move_to_end(w, last=False)
        self.trim(visible)

    def trim(self, visible: set):
        limit = max(self.capacity, 2 * len(visible))
        for wid in list(self._lru):
            if len(self._lru) <= limit:
                break
            if wid in visible:
                continue
            wid.unload_pixmap()
            del self._lru[wid]

    def clear(self):
        self._lru.clear()


class Grid(UScrollArea):
    MAX_THUMBS = 80
    rename_file = pyqtSignal(NameUrlItem)
    menu_sort_update = pyqtSignal()
    total_count_update = pyqtSignal(TotalCountItem)
    bar_path_update = pyqtSignal(str)
    move_slider = pyqtSignal(int)
    go_to_widget = pyqtSignal(str)
    paste_files = pyqtSignal()
    img_convert_win = pyqtSignal(list)
    collage = pyqtSignal(list)

    grid_spacing = 5
    files_icon = Utils.scaled(
        qimage=QImage(os.path.join(Static.internal_images_dir, "files.png")),
        size=64
    )
    key_navi = {
        Qt.Key.Key_Left: (0, -1),
        Qt.Key.Key_Right: (0, 1),
        Qt.Key.Key_Up: (-1, 0),
        Qt.Key.Key_Down: (1, 0)
    }

    def __init__(self, main_win_item: MainWinItem):
        super().__init__()
        self.setWidgetResizable(True)
        self.horizontalScrollBar().setDisabled(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.base_signals = BaseSignals()
        self.main_win_item: MainWinItem = main_win_item
        self.url_to_wid: dict[str, Thumb] = {}
        self.cell_to_wid: dict[tuple, Thumb] = {}
        self.selected_thumbs: list[Thumb] = []
        self.wid_under_mouse: Thumb = None
        self._no_items_label: NoItemsLabel | None = None
        self._last_cols = 0
        self._pixmap_pool = PixmapPool(capacity=self.MAX_THUMBS)

        self.grid_wid = QWidget()
        self.setWidget(self.grid_wid)
        self.origin_pos = QPoint()
        self.rubberBand = QRubberBand(QRubberBand.Shape.Rectangle, self.grid_wid)

        self.grid_layout = QGridLayout(self.grid_wid)
        self.grid_layout.setSpacing(self.grid_spacing)
        self.grid_layout.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )

    def reload_rubber(self):
        self.rubberBand.deleteLater()
        self.rubberBand = QRubberBand(QRubberBand.Shape.Rectangle, self.grid_wid)

    # grid.py, класс Grid
    def get_max_columns(self) -> int:
        thumb_w = Thumb.wid_width + self.grid_spacing
        if thumb_w <= 0:
            return 1
        total_w = self.viewport().width() - self.grid_spacing * 2
        return max(1, total_w // thumb_w)

    def bar_path_update_cmd(self, src: str):
        QTimer.singleShot(0, lambda: self.bar_path_update.emit(src))

    # grid.py, класс Grid
    def del_thumb(self, url: str):
        wid = self.url_to_wid.pop(url, None)
        if wid is None:
            return
        self._pixmap_pool.forget(wid)
        if wid in self.selected_thumbs:
            self.selected_thumbs.remove(wid)
        cell = (wid.data_item.row, wid.data_item.col)
        if self.cell_to_wid.get(cell) is wid:
            self.cell_to_wid.pop(cell)
        wid.deleteLater()

    def sort(self, update_text: bool = True):
        """
        update_text=False: только порядок. Нужен при событиях файлов,
        когда текст и размеры миниатюр уже актуальны и их пересчет дорог.
        """
        data_items = [i.data_item for i in self.url_to_wid.values()]
        sorted_data_items = DataItem.sort_(data_items, self.main_win_item.sort_item)
        new_url_to_wid = {}
        for i in sorted_data_items:
            wid = self.url_to_wid.get(i.abs_path)
            new_url_to_wid[i.abs_path] = wid
            if update_text:
                wid.set_text_and_size(self.main_win_item.sort_item)
        self.url_to_wid = new_url_to_wid

    def passes_filter(self, data_item: DataItem) -> bool:
        name = data_item.filename.lower()
        if Dynamic.word_filters:
            return any(Utils.search_match(i, name) for i in Dynamic.word_filters)
        else:
            return True

    def filter(self):
        # пустую сетку не фильтруем: метку «Ничего не найдено» и «Нет изображений» ставят другие методы
        if not self.url_to_wid:
            return
        visible_thumbs = 0
        for wid in self.url_to_wid.values():
            show_widget = self.passes_filter(wid.data_item)
            if show_widget:
                wid.data_item.must_hidden = False
                wid.show()
                visible_thumbs += 1
            else:
                wid.data_item.must_hidden = True
                wid.hide()
        # метка «нет файлов» только если фильтр действительно активен и ничего не подходит
        if visible_thumbs == 0 and Dynamic.word_filters:
            self.no_items_label_create(NoItemsLabel.no_filter)
        else:
            self.no_items_label_remove()

    # grid.py, класс Grid
    def resize_thumbs(self):
        old_size = Thumb.img_wid_pixmap_size
        Thumb.calculate_size()
        if Thumb.img_wid_pixmap_size == old_size:
            return
        for wid in self.url_to_wid.values():
            wid.set_text_and_size(self.main_win_item.sort_item)
            
    def rearrange_if_needed(self):
        """Перестраивает сетку только если изменилось число колонок."""
        cols = self.get_max_columns()
        if cols == self._last_cols:
            return
        self._last_cols = cols
        self.rearrange()

    def rearrange(self):
        self.grid_wid.hide()
        self.cell_to_wid.clear()
        cols = self.get_max_columns()
        visible_count = 0
        for thumb in self.url_to_wid.values():
            if thumb.data_item.must_hidden:
                continue
            row, col = divmod(visible_count, cols)
            self.add_widget_data(thumb, row, col)
            self.grid_layout.addWidget(thumb, row, col)
            visible_count += 1
        self.grid_wid.show()

    def add_widget_data(self, wid: Thumb, row: int, col: int):
        wid.data_item.row, wid.data_item.col = row, col
        self.cell_to_wid[row, col] = wid
        self.url_to_wid[wid.data_item.abs_path] = wid

    def open_thumb(self):
        if not self.selected_thumbs or self.wid_under_mouse is None:
            return
        if len(self.selected_thumbs) == 1:
            if self.wid_under_mouse.data_item.type_ == Static.folder_type:
                self.base_signals.history_item.emit(
                    self.wid_under_mouse.data_item.abs_path
                )
                self.base_signals.load_st_grid.emit(
                    self.wid_under_mouse.data_item.abs_path
                )
                return
            url_to_data_item = {
                url: wid.data_item
                for url, wid in self.url_to_wid.items()
                if wid.data_item.type_ != Static.folder_type
                and wid.data_item.must_hidden != True
            }
            is_selection = False
        else:
            url_to_data_item = {
                wid.data_item.abs_path: wid.data_item
                for wid in self.selected_thumbs
                if wid.data_item.type_ != Static.folder_type
                and wid.data_item.must_hidden != True
            }
            is_selection = True
        if url_to_data_item:
            item = ImgViewItem(
                current_url=self.wid_under_mouse.data_item.abs_path,
                url_to_data_item=url_to_data_item,
                is_selection=is_selection
            )
            self.base_signals.img_view.emit(item)

    def fav_cmd(self, offset: int, src: str):
        if offset == 1:
            item = NameUrlItem(
                name=os.path.basename(src),
                url=src
            )
            self.base_signals.new_fav.emit(item)
        else:
            self.base_signals.remove_fav.emit(src)

    def setup_urls_to_copy(self):
        ClipboardItemGlob.src_dir = self.main_win_item.abs_current_dir
        ClipboardItemGlob.src_urls.clear()
        for i in self.selected_thumbs:
            ClipboardItemGlob.src_urls.append(i.data_item.abs_path)

    def no_items_label_remove(self):
        label = self._no_items_label
        if label is not None:
            label.deleteLater()
            self._no_items_label = None

    def no_items_label_create(self, text: str):
        # Всегда удаляем старую метку, чтобы не было дублей
        self.no_items_label_remove()
        # Метка живёт поверх viewport, а не в grid_layout,
        # поэтому не влияет на расположение миниатюр
        self._no_items_label = NoItemsLabel(text, self.viewport())
        self._place_no_items_label()
        self._no_items_label.show()

    def _place_no_items_label(self):
        label = self._no_items_label
        if label is not None:
            label.setGeometry(self.viewport().rect())
            label.raise_()

    def resizeEvent(self, a0):
        super().resizeEvent(a0)
        self._place_no_items_label()

    def clear_selected_widgets(self):
        for i in self.selected_thumbs:
            i.set_no_frame()
        self.selected_thumbs.clear()

    def select_single_thumb(self, item: DataItem | Thumb):
        if isinstance(item, DataItem):
            thumb = self.url_to_wid.get(item.abs_path)
            if thumb is None:
                return
        else:
            thumb = item
        self.bar_path_update_cmd(thumb.data_item.abs_path)
        self.clear_selected_widgets()
        self.selected_thumbs.append(thumb)
        thumb.set_frame()

    def select_multiple_thumb(self, wid: Thumb):
        if isinstance(wid, Thumb):
            self.selected_thumbs.append(wid)
            wid.set_frame()

    # grid.py, класс Grid
    def get_wid_under_mouse(self, a0: QMouseEvent) -> Thumb | None:
        """Миниатюра, если клик попал в её pixmap или имя. Проверка по фактическим координатам."""
        p = self.grid_wid.mapFrom(self, a0.pos())
        for wid in self.cell_to_wid.values():
            if not wid.geometry().contains(p):
                continue
            if not wid.is_hit(wid.mapFrom(self.grid_wid, p)):
                continue
            # миниатюра должна принадлежать именно этой сетке
            if self.url_to_wid.get(wid.data_item.abs_path) is not wid:
                return None
            return wid
        return None

    def open_img_convert_win(self, urls: list[str]):
        urls = [i for i in urls if i.endswith(ImgUtils.ext_all)]
        self.img_convert_win.emit(urls)

    def set_transparent_thumbs(self):
        for i in self.selected_thumbs:
            i.img_wid.set_opacity(50)
            i.white_text_wid.set_opacity(50)

    def setup_clipboard(self, is_cut: bool):
        if is_cut:
            self.set_transparent_thumbs()
        ClipboardItemGlob.set_is_cut(is_cut)
        self.setup_urls_to_copy()

    def rename_file_cmd(self, filepath: str):
        item = NameUrlItem(
            name=os.path.basename(filepath),
            url=filepath
        )
        self.rename_file.emit(item)

    def folder_actions(self):
        if self.wid_under_mouse:
            root = self.wid_under_mouse.data_item.abs_path
        else:
            root = self.main_win_item.abs_current_dir

        self.context_menu.add_action(
            action=self.context_actions.new_main_win,
            callback=lambda: self.base_signals.new_main_win.emit(root)
        )
        if root in JsonData.favs:
            self.context_menu.add_action(
                action=self.context_actions.fav_remove,
                callback=lambda: self.fav_cmd(-1, root)
            )
        else:
            self.context_menu.add_action(
                action=self.context_actions.fav_add,
                callback=lambda: self.fav_cmd(1, root)
            )

    def base_thumb_actions(self):
        img_urls = []
        all_urls = []
        data_items = []
        for i in self.selected_thumbs:
            if i.data_item.type_ != Static.folder_type:
                img_urls.append(i.data_item.abs_path)
                data_items.append(i.data_item)
            all_urls.append(i.data_item.abs_path)
        self.context_menu.add_action(
            action=self.context_actions.open_thumb,
            callback=lambda: self.open_thumb()
        )
        if self.wid_under_mouse.data_item.type_ == Static.folder_type:
            self.folder_actions()
        else:
            self.context_menu.add_menu(
                menu=self.context_menus.open_in_app_menu,
                callback=lambda app_path: self.base_signals.open_in_app.emit((img_urls, app_path))
            )
            # self.context_menu.addSeparator()
            self.context_menu.add_action(
                action=self.context_actions.convert_to_jpg,
                callback=lambda: self.open_img_convert_win(img_urls)
            )
            if len(img_urls) > 1:
                self.context_menu.add_action(
                    action=self.context_actions.collage,
                    callback=lambda: self.collage.emit(data_items)
                )

        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.win_info,
            callback=lambda: self.base_signals.info.emit(all_urls)
        )
        self.context_menu.add_action(
            action=self.context_actions.rename,
            callback=lambda p=self.wid_under_mouse.data_item.abs_path: self.rename_file_cmd(p)
        )
        self.context_menu.add_action(
            action=self.context_actions.reveal,
            callback=lambda: self.base_signals.reveal_urls.emit(all_urls)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.copy_path,
            callback=lambda: self.base_signals.copy_urls.emit(all_urls)
        )
        self.context_menu.add_action(
            action=self.context_actions.copy_name,
            callback=lambda: self.base_signals.copy_names.emit(all_urls)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.cut_files,
            callback=lambda: self.setup_clipboard(is_cut=True)
        )
        self.context_menu.add_action(
            action=self.context_actions.copy_files,
            callback=lambda: self.setup_clipboard(is_cut=False)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.remove_files,
            callback=lambda: self.base_signals.remove_urls.emit(all_urls)
        )

    def base_grid_actions(self):
        urls = [self.main_win_item.abs_current_dir, ]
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

    def select_range_to(self, target: Thumb):
        """Shift-клик: выделить диапазон от последней выделенной миниатюры до target."""
        if not self.selected_thumbs:
            self.select_multiple_thumb(target)
            return
        anchor = self.selected_thumbs[-1].data_item
        keys = sorted(self.cell_to_wid)  # порядок по строкам и колонкам
        a_key = (anchor.row, anchor.col)
        t_key = (target.data_item.row, target.data_item.col)
        if a_key not in self.cell_to_wid or t_key not in self.cell_to_wid:
            return
        lo, hi = sorted((keys.index(a_key), keys.index(t_key)))
        for key in keys[lo:hi + 1]:
            wid = self.cell_to_wid.get(key)
            if wid is not None and wid not in self.selected_thumbs:
                self.select_multiple_thumb(wid)

    def mouseReleaseEvent(self, a0: QMouseEvent):
        if a0.button() != Qt.MouseButton.LeftButton:
            return
        elif self.rubberBand.isVisible():
            release_pos = self.grid_wid.mapFrom(self, a0.pos())
            rect = QRect(self.origin_pos, release_pos).normalized()
            self.rubberBand.hide()
            ctrl = a0.modifiers() in (Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier)
            for wid in self.cell_to_wid.values():
                top_left = wid.mapTo(self.grid_wid, QPoint(0, 0))
                intersects = rect.intersects(QRect(top_left, wid.size()))
                if intersects:
                    if ctrl:
                        if wid in self.selected_thumbs:
                            wid.set_no_frame()
                            self.selected_thumbs.remove(wid)
                        else:
                            self.select_multiple_thumb(wid)
                    else:
                        if wid not in self.selected_thumbs:
                            self.select_multiple_thumb(wid)
                else:
                    if not ctrl and wid in self.selected_thumbs:
                        wid.set_no_frame()
                        self.selected_thumbs.remove(wid)

        elif self.wid_under_mouse is None:
            self.clear_selected_widgets()
            self.bar_path_update_cmd(self.main_win_item.abs_current_dir)

        elif a0.modifiers() == Qt.KeyboardModifier.ShiftModifier:
            self.select_range_to(self.wid_under_mouse)

        elif a0.modifiers() == Qt.KeyboardModifier.ControlModifier:
            # комманд клик: был выделен виджет, снять выделение
            if self.wid_under_mouse in self.selected_thumbs:
                self.selected_thumbs.remove(self.wid_under_mouse)
                self.wid_under_mouse.set_no_frame()
            # комманд клик: виджет не был виделен, выделить
            else:
                self.select_multiple_thumb(self.wid_under_mouse)
                self.bar_path_update_cmd(self.wid_under_mouse.data_item.abs_path)
        else:
            self.select_single_thumb(self.wid_under_mouse)

        item = TotalCountItem(
            selected=len(self.selected_thumbs),
            total=len(self.cell_to_wid)
        )
        self.total_count_update.emit(item)

    def mouseDoubleClickEvent(self, a0):
        if self.wid_under_mouse:
            self.select_single_thumb(self.wid_under_mouse)
            self.open_thumb()

    def mousePressEvent(self, a0):
        if a0.button() == Qt.MouseButton.LeftButton:
            self.origin_pos = self.grid_wid.mapFrom(self, a0.pos())
            self.wid_under_mouse = self.get_wid_under_mouse(a0)
        return super().mousePressEvent(a0)

    def mouseMoveEvent(self, a0):
        try:
            current_pos = self.grid_wid.mapFrom(self, a0.pos())
            distance = (current_pos - self.origin_pos).manhattanLength()
        except AttributeError as e:
            Utils.print_error()
            return
        if distance < QApplication.startDragDistance():
            return
        if self.wid_under_mouse is None and not self.rubberBand.isVisible():
            self.rubberBand.setGeometry(QRect(self.origin_pos, QSize()))
            self.rubberBand.show()
        if self.rubberBand.isVisible():
            rect = QRect(self.origin_pos, current_pos).normalized()
            self.rubberBand.setGeometry(rect)
            return
        if self.wid_under_mouse not in self.selected_thumbs:
            self.select_single_thumb(self.wid_under_mouse)
        self.drag = QDrag(self)
        self.mime_data = QMimeData()
        img_ = QPixmap.fromImage(self.files_icon)
        self.drag.setPixmap(img_)
        urls = [QUrl.fromLocalFile(i.data_item.abs_path) for i in self.selected_thumbs]
        if urls:
            self.mime_data.setUrls(urls)
        if self.wid_under_mouse:
            self.bar_path_update_cmd(self.wid_under_mouse.data_item.abs_path)
        item = TotalCountItem(
            selected=len(self.selected_thumbs),
            total=len(self.cell_to_wid)
        )
        self.total_count_update.emit(item)
        self.drag.setMimeData(self.mime_data)
        self.setup_urls_to_copy()
        self.drag.exec(Qt.DropAction.CopyAction)
        return super().mouseMoveEvent(a0)

    def keyPressEvent(self, a0: QKeyEvent | None) -> None:
        if a0.modifiers() & Qt.KeyboardModifier.ControlModifier:

            if a0.key() == Qt.Key.Key_X:
                self.set_transparent_thumbs()
                ClipboardItemGlob.set_is_cut(True)
                self.setup_urls_to_copy()

            elif a0.key() == Qt.Key.Key_C:
                ClipboardItemGlob.set_is_cut(False)
                self.setup_urls_to_copy()

            elif a0.key() == Qt.Key.Key_Up:
                self.base_signals.level_up.emit()

            elif a0.key() == Qt.Key.Key_Down:
                # если есть выделенные виджеты, то берется url последнего из списка
                if self.selected_thumbs:
                    self.wid_under_mouse = self.selected_thumbs[-1]
                    if self.wid_under_mouse:
                        self.select_single_thumb(self.wid_under_mouse)
                        self.open_thumb()

            elif a0.key() == Qt.Key.Key_I:
                if self.selected_thumbs:
                    self.wid_under_mouse = self.selected_thumbs[-1]
                    self.base_signals.info.emit(
                        [i.data_item.abs_path for i in self.selected_thumbs]
                    )
                else:
                    data = DataItem(self.main_win_item.abs_current_dir)
                    data.set_properties()
                    self.base_signals.info.emit([data.abs_path, ])

            elif a0.key() == Qt.Key.Key_Equal:
                new_value = Dynamic.current_pixmap_size_index + 1
                if new_value <= len(Static.thumb_widget_pixmap_size) - 1:
                    self.move_slider.emit(new_value)

            elif a0.key() == Qt.Key.Key_Minus:
                new_value = Dynamic.current_pixmap_size_index - 1
                if new_value >= 0:
                    self.move_slider.emit(new_value)

            elif a0.key() == Qt.Key.Key_A:
                self.clear_selected_widgets()
                for cell, wid in self.cell_to_wid.items():
                    self.select_multiple_thumb(wid)

            elif a0.key() == Qt.Key.Key_Backspace:
                urls = [i.data_item.abs_path for i in self.selected_thumbs]
                self.base_signals.remove_urls.emit(urls)

        elif a0.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return):
            if self.selected_thumbs:
                self.wid_under_mouse = self.selected_thumbs[-1]
                if self.wid_under_mouse:
                    if not a0.isAutoRepeat():
                        self.open_thumb()

        elif a0.key() in self.key_navi:
            offset = self.key_navi.get(a0.key())

            if not self.cell_to_wid:
                return

            if not self.selected_thumbs:
                self.wid_under_mouse = self.cell_to_wid.get((0, 0))
                if len(self.url_to_wid.values()) == 1:
                    self.select_single_thumb(self.wid_under_mouse)
                    return
            else:
                self.wid_under_mouse = self.selected_thumbs[-1]
            # если нет даже первого виджета значит сетка пуста
            if not self.wid_under_mouse:
                return
            coords = (
                self.wid_under_mouse.data_item.row + offset[0],
                self.wid_under_mouse.data_item.col + offset[1]
            )
            next_wid = self.cell_to_wid.get(coords)
            if next_wid is None:
                if a0.key() == Qt.Key.Key_Right:
                    coords = (
                        self.wid_under_mouse.data_item.row + 1,
                        0
                    )
                elif a0.key() == Qt.Key.Key_Left:
                    coords = (
                        self.wid_under_mouse.data_item.row - 1,
                        self.get_max_columns() - 1
                    )
                next_wid = self.cell_to_wid.get(coords)
            if next_wid:
                self.select_single_thumb(next_wid)
                self.ensureWidgetVisible(next_wid)
                self.wid_under_mouse = next_wid

        item = TotalCountItem(
            selected=len(self.selected_thumbs),
            total=len(self.cell_to_wid)
        )
        self.total_count_update.emit(item)
        return super().keyPressEvent(a0)

    def contextMenuEvent(self, a0: QContextMenuEvent | None) -> None:
        self.wid_under_mouse = self.get_wid_under_mouse(a0)
        # клик по пустой сетке
        if not self.wid_under_mouse:
            self.clear_selected_widgets()
        # клик по виджету
        else:
            # если не было выделено ни одного виджет ранее
            # то выделяем кликнутый
            if not self.selected_thumbs:
                self.select_single_thumb(self.wid_under_mouse)
            # если есть выделенные виджеты, но кликнутый виджет не выделен
            # то снимаем выделение с других и выделяем кликнутый
            elif self.wid_under_mouse not in self.selected_thumbs:
                self.select_single_thumb(self.wid_under_mouse)
        item = TotalCountItem(
            selected=len(self.selected_thumbs),
            total=len(self.cell_to_wid)
        )
        self.total_count_update.emit(item)
        self.context_menu = UMenu()
        self.context_actions = Actions(self.context_menu)
        self.context_menus = Menus(self.context_menu, self.main_win_item)

    def deleteLater(self):
        urls = [i.data_item.abs_path for i in self.selected_thumbs]
        self.main_win_item.urls_to_select = urls
        return super().deleteLater()