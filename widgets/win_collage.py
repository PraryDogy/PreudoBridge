import io  # Встроенный модуль Python для BytesIO

from PIL import Image, ImageEnhance
from PyQt6.QtCore import (QBuffer, QIODevice,  # QBuffer импортируется отсюда
                          Qt, QTimer)
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QGridLayout, QLabel, QScrollArea, QVBoxLayout,
                             QWidget)

from cfg import JsonData, Static
from system.items import DataItem
from system.shared_utils import ImgUtils
from system.utils import Utils

from ._base_widgets import UMainWidget


def _src_pixmap(item: DataItem) -> QPixmap | None:
    """Миниатюра для коллажа. Если картинку выгрузили, читаем её заново с диска."""
    if item.qimages:
        return QPixmap.fromImage(item.qimages["src"])
    arr = ImgUtils.read_img(item.abs_path)
    if arr is None:
        return None
    qimage = Utils.display_qimage(ImgUtils.resize(arr, Static.max_thumb_size))
    return QPixmap.fromImage(qimage) if qimage is not None else None


class WinCollage(UMainWidget):
    ww, hh = 700, 700
    title = "Коллаж"

    def __init__(self, data_items: list[DataItem]):
        super().__init__()
        self.set_always_on_top()
        self.set_close_only()
        self.resize(self.ww, self.hh)
        self.setWindowTitle(self.title)
        self.central_layout.setContentsMargins(0, 0, 0, 0)

        self.pixmaps: list[QPixmap] = [
            p for p in (_src_pixmap(i) for i in data_items) if p is not None
        ]
        self.image_labels: list[QLabel] = []

        self.resize_timer = QTimer()
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.rebuild_grid)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll_area.setStyleSheet(
            "QScrollArea { border: none; background-color: black; }"
        )

        self.container = QWidget()
        self.container.setStyleSheet("background-color: black;")
        self.grid_layout = QGridLayout(self.container)
        
        self.grid_layout.setSpacing(10)
        self.grid_layout.setContentsMargins(0, 20, 0, 20)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setWidget(self.container)
        self.central_layout.addWidget(self.scroll_area)

        self.container.hide()
        self.rebuild_grid()
        self.container.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.resize_timer.isActive():
            self.resize_timer.start(300)

    def rebuild_grid(self):
        while self.grid_layout.count() > 0:
            item = self.grid_layout.takeAt(0)
            widget = item.widget()
            widget.deleteLater()
        self.image_labels.clear()

        columns = self.width() // Static.max_thumb_size

        for index, orig_pixmap in enumerate(self.pixmaps):
            row, col = divmod(index, columns)
            label = QLabel()
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setPixmap(orig_pixmap)
            label.setFixedSize(Static.max_thumb_size, Static.max_thumb_size)
            self.grid_layout.addWidget(label, row, col)
            self.image_labels.append(label)

    def increase_sharpness_pillow(self, pixmap: QPixmap, factor: float = 2.0) -> QPixmap:
        # 1. Конвертируем QPixmap в PIL Image через QBuffer
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(buffer, "PNG")
        
        # buffer.data().data() возвращает bytes, которые читает io.BytesIO
        pil_img = Image.open(io.BytesIO(buffer.data().data()))
        
        # 2. Повышаем резкость (1.0 — оригинал, 2.0 — в два раза резче)
        enhancer = ImageEnhance.Sharpness(pil_img)
        sharper_pil_img = enhancer.enhance(factor)
        
        # 3. Конвертируем обратно в QPixmap
        output_buffer = io.BytesIO()
        sharper_pil_img.save(output_buffer, format="PNG")
        
        new_pixmap = QPixmap()
        new_pixmap.loadFromData(output_buffer.getvalue())
        return new_pixmap


    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.deleteLater()
        return super().keyPressEvent(event)
