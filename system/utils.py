import hashlib
import inspect
import os
import subprocess
import traceback
from datetime import datetime

import numpy as np
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QImage, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

from cfg import Static
from system.display_profile import get_display_color


class Utils:
    _fs_cache: dict[int, str] = {}
    search_reverse_min_len = 6

    @classmethod
    def search_match(cls, word: str, filename: str) -> bool:
        """
        Совпадение слова поиска и имени файла в обе стороны:
        - слово содержится в имени: "R01-123" находит "R01-1230d-awfw";
        - имя без расширения содержится в слове: "R01-1230d-awfw" находит "R01-123".
        Короткие имена обратно не сравниваются, иначе найдётся почти всё.
        """
        word = word.strip().lower()
        full = filename.lower()
        if not word:
            return False
        if word in full:
            return True
        stem = os.path.splitext(full)[0]
        return len(stem) >= cls.search_reverse_min_len and stem in word

    @classmethod
    def write_to_clipboard(cls, text: str):
        clipboard = QApplication.clipboard()
        clipboard.setText(text)
        return True

    @classmethod
    def read_from_clipboard(cls):
        clipboard = QApplication.clipboard()
        return clipboard.text()

    @classmethod
    def open_in_app(cls, path: str, app_path: str):
        if app_path:
            subprocess.Popen(["open", "-a", app_path, path])
        else:
            subprocess.Popen(["open", path])

    @classmethod
    def print_error(cls):
        print()
        print("Исключение обработано.")
        print(traceback.format_exc())
        print()

    @classmethod
    def qimage_from_array(cls, image: np.ndarray) -> QImage | None:
        """Чистое преобразование массива в QImage. Цвет не трогает: данные уже в нужном пространстве."""
        try:
            image = np.ascontiguousarray(image)
            if image.ndim == 2:
                height, width = image.shape
                return QImage(image.data, width, height, width,
                              QImage.Format.Format_Grayscale8).copy()
            if image.ndim == 3 and image.shape[2] in (3, 4):
                height, width, channels = image.shape
                fmt = (QImage.Format.Format_RGB888 if channels == 3
                       else QImage.Format.Format_RGBA8888)
                return QImage(image.data, width, height,
                              channels * width, fmt).copy()
            print(f"qimage_from_array: channels trouble {image.shape}")
            return None
        except Exception as e:
            print(f"qimage_from_array: {e}")
            return None

    @classmethod
    def display_qimage(cls, srgb: np.ndarray) -> QImage | None:
        """Единственная точка для декодированных картинок: sRGB-массив -> QImage в цветах экрана."""
        return cls.qimage_from_array(get_display_color().srgb_to_display(srgb))

    @classmethod
    def create_thumb_path(cls, filename: str, mod: int, rel_parent, fs_id: str):
        """
        Создает hash:
        имя файла + дата модицикации + относительный путь к родителю + fs_id
        Создает папку при необходимости.
        fs_id: смотри system > utils > Utils > get_fs_id
        """
        string = f"{filename}{mod}{rel_parent}{fs_id}"
        hash = hashlib.md5(string.encode('utf-8')).hexdigest() + ".jpg"
        new_folder = os.path.join(Static.external_thumbs_dir, hash[:2])
        os.makedirs(new_folder, exist_ok=True)
        return os.path.join(new_folder, hash)

    @classmethod
    def write_thumb(cls, thumb_path: str, thumb_array: np.ndarray) -> bool:
        """
        Пишет превью атомарно: сначала во временный файл, потом rename.
        Массив ожидается в RGB (как возвращает ImgUtils).
        """
        try:
            import cv2
            arr = thumb_array
            if arr.ndim == 2:
                img = arr
            elif arr.shape[2] == 3:
                img = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            elif arr.shape[2] == 4:  # JPEG не хранит альфу
                img = cv2.cvtColor(arr[:, :, :3], cv2.COLOR_RGB2BGR)
            else:
                print(f"write_thumb: неподдерживаемое число каналов {arr.shape}")
                return False
            base, ext = os.path.splitext(thumb_path)
            tmp_path = f"{base}.part{ext}"  # cv2 выбирает формат по расширению
            if not cv2.imwrite(tmp_path, img):
                return False
            os.replace(tmp_path, thumb_path)
            return True
        except Exception as e:
            print(f"write_thumb: ошибка записи thumb на диск: {e}")
            return False

    @classmethod
    def read_thumb(cls, thumb_path: str) -> np.ndarray | None:
        try:
            import cv2
            if os.path.exists(thumb_path):
                img = cv2.imread(thumb_path, cv2.IMREAD_UNCHANGED)
                if img is None:
                    return None
                if len(img.shape) == 2:  # grayscale
                    return img
                elif img.shape[2] == 3:  # BGR → RGB
                    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                elif img.shape[2] == 4:  # BGRA → RGBA
                    return cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA)
                else:
                    return img
            return None
        except Exception as e:
            print(f"read_thumb: ошибка чтения thumb: {e}")
            return None

        
    @classmethod
    def get_now(cls):
        return int(datetime.now().replace(microsecond=0).timestamp())
        
    @classmethod
    def scaled(cls, qimage: QImage, size: int, dpr: int = 2):
        scaled = qimage.scaled(
            int(size * dpr),
            int(size * dpr),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        scaled.setDevicePixelRatio(dpr)
        return scaled
    
    @classmethod
    def fill_missing_methods(cls, from_cls: callable, to_cls: callable):
        for name, func in inspect.getmembers(from_cls, inspect.isfunction):
            if not hasattr(to_cls, name):
                setattr(to_cls, name, lambda *a, **kw: None)
    
    @classmethod
    def render_svg(cls, path: str, size: int) -> QImage:
        size = QSize(size, size)
        renderer = QSvgRenderer(path)

        image = QImage(
            size,
            QImage.Format.Format_ARGB32_Premultiplied
        )
        image.fill(Qt.GlobalColor.transparent)

        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        renderer.render(painter)
        painter.end()

        return image
    
    @classmethod
    def get_fs_id_cached(cls, abs_path: str) -> str:
        """
        То же, что get_fs_id, но результат кэшируется по st_dev:
        папки одного тома имеют один fs_id, не нужно вызывать df/diskutil
        на каждую подпапку.
        """
        dev = os.stat(abs_path).st_dev
        if dev not in cls._fs_cache:
            cls._fs_cache[dev] = cls.get_fs_id(abs_path)
        return cls._fs_cache[dev]

    @classmethod
    def get_fs_id(cls, abs_path: str):
        """
        Возвращает fs_id:
        - для smb: //Loshkarev%40mjf.lan@192.168.10.121/shares
        - для локальных дисков: 59897B99-3094-42BD-9C51-56F1FF7191B6
        """

        df_res = subprocess.run(
            ["df", abs_path],
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        lines = df_res.stdout.splitlines()
        device, mp = lines[1].split()[0], lines[1].split()[-1]

        # получаем UUID
        du_res = subprocess.run(
            ["diskutil", "info", device],
            capture_output=True,
            text=True,
            encoding="utf-8"
        )

        uuid = None
        for line in du_res.stdout.splitlines():
            if "Volume UUID" in line:
                uuid = line.split(":")[1].strip()
                break

        if uuid:
            fs_id = uuid
        else:
            fs_id = device

        return fs_id

    @classmethod
    def get_rel_parent(cls, abs_path: str):
        if abs_path.startswith("/Users"):
            return abs_path
        else:
            splited = abs_path.strip(os.sep).split(os.sep)
            return os.sep + os.sep.join(splited[2:])
        
    @classmethod
    def qiconed_resize(cls, pixmap: QPixmap, max_side: int) -> QPixmap:
        return QIcon(pixmap).pixmap(QSize(max_side, max_side))