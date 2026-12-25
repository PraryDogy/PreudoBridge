import os
import struct
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

from cfg import Static
from system.image_reader import ImageReader, ImageReaderDispatcher, ThumbReader


class SharedUtils:
                                
    @classmethod
    def get_f_size(cls, bytes_size: int, round_value: int = 2) -> str:
        def format_size(size: float) -> str:
            if round_value == 0:
                return str(int(round(size)))
            return str(round(size, round_value))

        if bytes_size < 1024:
            return f"{bytes_size} байт"
        elif bytes_size < pow(1024, 2):
            return f"{format_size(bytes_size / 1024)} КБ"
        elif bytes_size < pow(1024, 3):
            return f"{format_size(bytes_size / pow(1024, 2))} МБ"
        elif bytes_size < pow(1024, 4):
            return f"{format_size(bytes_size / pow(1024, 3))} ГБ"
        elif bytes_size < pow(1024, 5):
            return f"{format_size(bytes_size / pow(1024, 4))} ТБ"
        return f"{format_size(bytes_size / pow(1024, 5))} ПБ"

    @classmethod
    def get_f_date(cls, timestamp_: int, date_only: bool = False) -> str:
        date = datetime.fromtimestamp(timestamp_).replace(microsecond=0)
        now = datetime.now()
        today = now.date()
        yesterday = today - timedelta(days=1)

        if date.date() == today:
            return f"сегодня {date.strftime('%H:%M')}"
        elif date.date() == yesterday:
            return f"вчера {date.strftime('%H:%M')}"
        else:
            return date.strftime("%d.%m.%y %H:%M")
        

class ImgUtils:
    ext_jpeg = (
            ".jpg", ".JPG",
            ".jpeg", ".JPEG",
            ".jpe", ".JPE",
            ".jfif", ".JFIF",
            ".bmp", ".BMP",
            ".dib", ".DIB",
            ".webp", ".WEBP",
            ".ppm", ".PPM",
            ".pgm", ".PGM",
            ".pbm", ".PBM",
            ".pnm", ".PNM",
            ".gif", ".GIF",
            ".ico", ".ICO",
            ".heic", ".HEIC",
            ".heif", ".HEIF"
        )

    ext_tiff = (
        ".tif", ".TIF",
        ".tiff", ".TIFF",
    )

    ext_psd = (
        ".psd", ".PSD",
        ".psb", ".PSB",
    )

    ext_png = (
        ".png", ".PNG",
    )

    ext_raw = (
        ".nef", ".NEF",
        ".cr2", ".CR2",
        ".cr3", ".CR3",
        ".arw", ".ARW",
        ".raf", ".RAF",
        ".dng", ".DNG",
        ".rw2", ".RW2",
        ".orf", ".ORF",
        ".srw", ".SRW",
        ".pef", ".PEF",
        ".rwl", ".RWL",
        ".mos", ".MOS",
        ".kdc", ".KDC",
        ".mrw", ".MRW",
        ".x3f", ".X3F",
    )

    ext_video = (
        ".avi", ".AVI",
        ".mp4", ".MP4",
        ".mov", ".MOV",
        ".mkv", ".MKV",
        ".wmv", ".WMV",
        ".flv", ".FLV",
        ".webm", ".WEBM",
    )

    ext_icns = (
        ".icns", ".ICNS",
    )

    ext_svg = (
        ".svg", ".SVG"
    )

    ext_all = (
        *ext_jpeg,
        *ext_tiff,
        *ext_psd,
        *ext_png,
        *ext_raw,
        *ext_video,
        *ext_icns,
        # *ext_svg,
    )

    @classmethod
    def get_broken_image(cls) -> np.ndarray:
        path = Path(os.path.join(Static.internal_images_dir, "broken_image.jpg"))
        with Image.open(path) as img:
            return np.array(img.convert("RGB"))

    @classmethod
    def read_img(cls, path: str) -> np.ndarray | None:
        """Как в miuz: sRGB-массив или None при ошибке чтения."""
        return ImageReader.read_img(path)

    @classmethod
    def read_thumb(cls, path: str, size: int) -> np.ndarray:
        """Миниатюра для сетки: JPEG декодируется с уменьшением, без полного кадра и ICC на полном размере."""
        arr = ImageReaderDispatcher.read(path, is_fast_read=True, max_size=size)
        if arr is None:
            return cls.get_broken_image()
        return arr

    @classmethod
    def resize(cls, image: np.ndarray | None, size: int) -> np.ndarray:
        """Как в miuz: вписывание по большей стороне. None заменяется заглушкой."""
        if image is None:
            image = cls.get_broken_image()
        return ThumbReader._fit(image, size)

    @classmethod
    def get_psd_size(cls, path):
        with open(path, "rb") as f:
            header = f.read(26)

        if header[:4] != b"8BPS":
            raise ValueError("Не PSD")

        height, width = struct.unpack(">II", header[14:22])
        return width, height

    @classmethod
    def read_icc(cls, path: str):
        try:
            with Image.open(path) as img:
                icc_profile = img.info.get('icc_profile')
                if icc_profile:
                    return icc_profile  # уже байты
        except Exception as e:
            print("error profile read:", e)
        return None


class PathFinder:
    def __init__(self, input_path: str):
        super().__init__()
        self.input_path: str = rf"{input_path}"
        self.mounted_disks: list[str] = self.get_mounted_disks()
        self.Macintosh_HD: str = self.get_Macintosh_HD()
        if self.Macintosh_HD in self.mounted_disks:
            self.mounted_disks.remove(self.Macintosh_HD)

    def get_result(self):
        bad_paths = (
            os.path.join(self.Macintosh_HD, "Volumes"),
            os.path.join(self.Macintosh_HD, "System", "Volumes")
        )
        fixed_path = self.input_path.strip(" \t\r\n'\"")
        fixed_path = os.sep + fixed_path.strip(os.sep)
        if fixed_path.startswith("/Users") and self.Macintosh_HD:
            fixed_path = f"{self.Macintosh_HD}{fixed_path}"

        if fixed_path in bad_paths:
            return None

        if os.path.exists(fixed_path):
            return fixed_path

        paths = self.add_to_start(fixed_path)
        paths.sort(key=len, reverse=True)

        for i in paths:
            if os.path.exists(i):
                return i
        return None
            
    def get_mounted_disks(self) -> list[str]:
        return [
            entry.path
            for entry in os.scandir("/Volumes")
            if entry.is_dir()
        ]

    def get_Macintosh_HD(self):
        user = os.path.expanduser("~")
        app_support = f"{user}/Library/Application Support"

        for i in self.mounted_disks:
            full_path = f"{i}{app_support}"
            if os.path.exists(full_path):
                return i
        return None

    def add_to_start(self, path: str) -> list[str]:
        """
        Пример:
        >>> splited_path = ["Volumes", "Shares-1", "Studio", "MIUZ", "Photo", "Art", "Raw", "2025"]
        [
            '/Volumes/Shares/Studio/MIUZ/Photo/Art/Raw/2025',
            '/Volumes/Shares/MIUZ/Photo/Art/Raw/2025',
            '/Volumes/Shares/Photo/Art/Raw/2025',
            ...
            '/Volumes'
            '/Volumes/Shares-1/Studio/MIUZ/Photo/Art/Raw/2025',
            '/Volumes/Shares-1/MIUZ/Photo/Art/Raw/2025',
            '/Volumes/Shares-1/Photo/Art/Raw/2025',
            ...
            '/Volumes'
        ]
        """
        new_paths = []
        chunk_list = [i for i in path.split(os.sep) if i]
        for vol in self.mounted_disks:
            chunk_list_copy = chunk_list.copy()
            while len(chunk_list_copy) > 0:
                new = vol + os.sep + os.path.join(*chunk_list_copy)
                new_paths.append(new)
                chunk_list_copy.pop(0)
        return new_paths

