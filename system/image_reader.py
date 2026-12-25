import io
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps

# Лёгкий модуль чтения изображений. Тяжёлые декодеры (cv2, rawpy, tifffile,
# pillow_heif) импортируются внутри методов, только когда они нужны.
Image.MAX_IMAGE_PIXELS = None

ICC_TIFF_TAG = 34675          # InterColorProfile
TIFF_ORIENTATION_TAG = 274    # Orientation

_TIFF_ORIENT = {
	2: Image.Transpose.FLIP_LEFT_RIGHT,
	3: Image.Transpose.ROTATE_180,
	4: Image.Transpose.FLIP_TOP_BOTTOM,
	5: Image.Transpose.TRANSPOSE,
	6: Image.Transpose.ROTATE_270,
	7: Image.Transpose.TRANSVERSE,
	8: Image.Transpose.ROTATE_90,
}

_heif_ready = False


def _log(msg: str, path: str = "", err: Exception | None = None) -> None:
	"""Единая точка для диагностики: всегда с именем файла."""
	tail = f" | {err}" if err is not None else ""
	print(f"[image_reader] {msg} | {path}{tail}", flush=True)


def _ensure_heif() -> None:
	"""Регистрирует декодер HEIF один раз, перед первым чтением HEIC/HEIF."""
	global _heif_ready
	if not _heif_ready:
		import pillow_heif
		pillow_heif.register_heif_opener()
		_heif_ready = True


class ImageReader:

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
		".ico", ".ICO",
		".heic", ".HEIC",
		".heif", ".HEIF",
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

	ext_gif = (
		".gif", ".GIF",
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
		".svg", ".SVG",
	)

	ext_all = (
		*ext_jpeg,
		*ext_tiff,
		*ext_psd,
		*ext_png,
		*ext_gif,
		*ext_raw,
		*ext_video,
		*ext_icns,
		*ext_svg,
	)

	# --- Определение формата ---

	@staticmethod
	def _sniff(path: str) -> str | None:
		"""Определяет формат по сигнатуре файла, а не по расширению."""
		try:
			with open(path, "rb") as f:
				head = f.read(4)
		except OSError:
			return None
		if head == b"8BPS":                      # PSD и PSB
			return "psd"
		if head in (b"II*\x00", b"MM\x00*"):     # TIFF (little/big endian)
			return "tiff"
		return None

	# --- Общий путь: любое растровое изображение -> sRGB uint8 RGB ---

	@staticmethod
	def _flatten(img: Image.Image) -> Image.Image:
		"""Прозрачность кладём на белый фон, остальные режимы не трогаем."""
		if img.mode == "P":
			img = img.convert("RGBA" if "transparency" in img.info else "RGB")
		if img.mode in ("RGBA", "LA"):
			img = img.convert("RGBA")
			bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
			return Image.alpha_composite(bg, img).convert("RGB")
		return img

	@classmethod
	def _to_srgb_array(cls, img: Image.Image, icc: bytes | None, path: str = "") -> np.ndarray:
		"""
		Единственное место, где цвет приводится к sRGB.
		icc=None означает «профиля нет»: изображение считается sRGB и просто конвертируется в RGB.
		"""
		img = cls._flatten(img)

		if icc and img.mode in ("RGB", "CMYK", "L"):
			try:
				src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
				dst = ImageCms.createProfile("sRGB")
				img = ImageCms.profileToProfile(img, src, dst, outputMode="RGB")
			except Exception as e:
				_log("icc transform failed, fallback to plain RGB", path, e)
				img = img.convert("RGB")
		else:
			img = img.convert("RGB")

		return np.asarray(img, dtype=np.uint8)

	@staticmethod
	def _normalize_tiff_array(arr: np.ndarray) -> np.ndarray:
		"""Приводит массив TIFF к (H, W), (H, W, 3) или (H, W, 4) uint8."""
		# Планарная раскладка (C, H, W) -> (H, W, C)
		if arr.ndim == 3 and arr.shape[0] in (3, 4) and arr.shape[-1] > 4:
			arr = np.moveaxis(arr, 0, -1)
		# Одноканальный (H, W, 1) -> (H, W)
		if arr.ndim == 3 and arr.shape[-1] == 1:
			arr = arr[..., 0]

		if arr.dtype == np.uint8:
			pass
		elif arr.dtype == np.uint16:
			arr = np.round(arr.astype(np.float32) * (255.0 / 65535.0)).astype(np.uint8)
		else:
			arr = arr.astype(np.float32)
			if arr.size and float(arr.max()) <= 1.0:
				arr *= 255.0
			arr = np.clip(np.round(arr), 0, 255).astype(np.uint8)

		if arr.ndim == 3:
			if arr.shape[-1] == 2:
				arr = arr[..., 0]
			elif arr.shape[-1] > 4:
				arr = arr[..., :3]
		return arr

	@classmethod
	def _pil_to_srgb(cls, img: Image.Image, path: str = "") -> np.ndarray:
		"""
		Общий путь для объектов Pillow: профиль читается ДО exif_transpose,
		потому что поворот может создать новый объект без info.
		"""
		icc = img.info.get("icc_profile")
		img = ImageOps.exif_transpose(img)
		return cls._to_srgb_array(img, icc, path)

	# --- Чтение по формату ---

	@classmethod
	def _read_gif(cls, path: str):
		try:
			with Image.open(path) as img:
				img.seek(0)
				return cls._pil_to_srgb(img, path)
		except Exception as e:
			_log("read gif error", path, e)
			return None

	@classmethod
	def _read_pil(cls, path: str):
		"""JPEG, PNG, WebP, BMP, HEIC, ICNS и другие форматы, которые читает Pillow."""
		try:
			if os.path.splitext(path)[1].lower() in (".heic", ".heif"):
				_ensure_heif()
			with Image.open(path) as img:
				return cls._pil_to_srgb(img, path)
		except Exception as e:
			_log("read pil error", path, e)
			return None

	@classmethod
	def _read_jpg(cls, path: str):
		return cls._read_pil(path)

	@classmethod
	def _read_png(cls, path: str):
		return cls._read_pil(path)

	@classmethod
	def _read_icns(cls, path: str):
		return cls._read_pil(path)

	@classmethod
	def _read_tiff(cls, path: str):
		import tifffile
		try:
			with tifffile.TiffFile(path) as tf:
				page = tf.pages[0]
				# CMYK и палитровые TIFF читает Pillow, tifffile их не разбирает
				if page.photometric in (tifffile.PHOTOMETRIC.SEPARATED,
				                        tifffile.PHOTOMETRIC.PALETTE):
					return cls._read_pil(path)

				# профиль и ориентацию берём до чтения пикселей
				icc_tag = page.tags.get(ICC_TIFF_TAG)
				icc = icc_tag.value if icc_tag else None
				orient_tag = page.tags.get(TIFF_ORIENTATION_TAG)
				orientation = orient_tag.value if orient_tag else 1
				arr = page.asarray()
		except Exception as e:
			_log("read tiff, tifffile error", path, e)
			return cls._read_pil(path)

		arr = cls._normalize_tiff_array(arr)
		img = Image.fromarray(np.ascontiguousarray(arr))

		if orientation in _TIFF_ORIENT:
			img = img.transpose(_TIFF_ORIENT[orientation])

		return cls._to_srgb_array(img, icc, path)

	@classmethod
	def _read_quicklook(cls, path: str, size: int = 5000, timeout: int = 120):
		with tempfile.TemporaryDirectory() as tmp_dir_name:
			tmp_dir = Path(tmp_dir_name)
			try:
				subprocess.run(
					["qlmanage", "-t", "-s", str(size), "-o", str(tmp_dir), path],
					check=True,
					stdout=subprocess.DEVNULL,
					stderr=subprocess.DEVNULL,
					timeout=timeout,
				)
			except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
				_log("quicklook failed", path, e)
				return None

			generated_files = list(tmp_dir.glob("*.png"))
			if not generated_files:
				_log("quicklook produced no file", path)
				return None

			# QuickLook отдаёт уже отрисованный PNG: профиль применён системой
			with Image.open(generated_files[0]) as img:
				return cls._to_srgb_array(img, None, path)

	@classmethod
	def _read_svg(cls, path: str):
		return None

	@classmethod
	def _read_raw(cls, path: str):
		import rawpy
		try:
			# https://github.com/letmaik/rawpy
			with rawpy.imread(path) as raw:
				thumb = raw.extract_thumb()

			if thumb.format == rawpy.ThumbFormat.JPEG:
				# эскиз камеры: профиль берём из него, если он есть; иначе это sRGB
				img = Image.open(io.BytesIO(thumb.data))
				return cls._pil_to_srgb(img, path)

			if thumb.format == rawpy.ThumbFormat.BITMAP:
				# сырой битмап эскиза без профиля: считаем sRGB
				img = Image.fromarray(thumb.data)
				return cls._to_srgb_array(img, None, path)

			_log("raw thumb format unsupported", path)
			return None
		except Exception as e:
			_log("read raw error", path, e)
			return None

	@classmethod
	def _read_movie(cls, path: str, time_sec=1):
		import cv2
		try:
			cap = cv2.VideoCapture(path)
			cap.set(cv2.CAP_PROP_POS_MSEC, time_sec * 1000)
			success, frame = cap.read()
			cap.release()
			if success:
				return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
			return None
		except Exception as e:
			_log("read movie error", path, e)
			return None

	@classmethod
	def read_img(cls, path: str) -> np.ndarray | None:
		ext = os.path.splitext(path)[1].lower()

		# RAW проверяем первым: CR2, NEF, DNG и др. основаны на TIFF
		if ext in cls.ext_raw:
			return cls._read_raw(path)
		if ext in cls.ext_video:
			return cls._read_movie(path)
		if ext in cls.ext_gif:
			return cls._read_gif(path)
		if ext in cls.ext_svg:
			return cls._read_svg(path)

		# PSD и PSB через QuickLook
		if ext in cls.ext_psd or cls._sniff(path) == "psd":
			return cls._read_quicklook(path)

		# Сигнатура важнее расширения: .jpg, который на деле TIFF, читается правильно
		if cls._sniff(path) == "tiff" or ext in cls.ext_tiff:
			return cls._read_tiff(path)

		if ext in cls.ext_icns or ext in cls.ext_png or ext in cls.ext_jpeg:
			return cls._read_pil(path)

		return None


class ThumbReader:
	"""
	Быстрое чтение миниатюр: встроенный эскиз, если он есть, иначе декодирование
	с уменьшением на уровне декодера. Полный размер не декодируется.
	Возвращает np.ndarray (H, W, 3) uint8 в sRGB или None.
	"""

	DEFAULT_MAX_SIZE = 512

	@classmethod
	def read_thumb(cls, path: str, max_size: int = DEFAULT_MAX_SIZE) -> np.ndarray | None:
		ext = os.path.splitext(path)[1].lower()

		try:
			if ext in ImageReader.ext_raw:
				arr = cls._raw_embedded(path, max_size)
			elif ext in ImageReader.ext_tiff or ImageReader._sniff(path) == "tiff":
				arr = cls._tiff_thumb(path, max_size)
			elif ext in ImageReader.ext_jpeg or ext in ImageReader.ext_png:
				arr = cls._pil_draft(path, max_size)
			else:
				# PSD, SVG, GIF, видео и прочее: быстрого пути нет
				return None
		except Exception as e:
			_log("thumb read error", path, e)
			return None

		if arr is None:
			return None
		return cls._fit(arr, max_size)

	@classmethod
	def _tiff_thumb(cls, path: str, max_size: int):
		"""
		TIFF через tifffile. Берём самую маленькую страницу пирамиды, у которой
		наибольшая сторона не меньше max_size; если таких нет, самую большую.
		Палитровые и CMYK-файлы tifffile не разбирает, их читаем полным путём.
		"""
		import tifffile

		with tifffile.TiffFile(path) as tf:
			base = tf.pages[0]
			if base.photometric in (tifffile.PHOTOMETRIC.SEPARATED,
			                        tifffile.PHOTOMETRIC.PALETTE):
				return ImageReader.read_img(path)

			# уровни пирамиды лежат в SubIFD основной страницы
			candidates = [base, *(base.pages or [])]

			def area(p) -> int:
				return p.shape[0] * p.shape[1]

			fitting = [p for p in candidates if max(p.shape[0], p.shape[1]) >= max_size]
			page = min(fitting, key=area) if fitting else max(candidates, key=area)

			icc_tag = base.tags.get(ICC_TIFF_TAG)
			icc = icc_tag.value if icc_tag else None
			orient_tag = base.tags.get(TIFF_ORIENTATION_TAG)
			orientation = orient_tag.value if orient_tag else 1

			arr = page.asarray()

		arr = ImageReader._normalize_tiff_array(arr)
		img = Image.fromarray(np.ascontiguousarray(arr))
		if orientation in _TIFF_ORIENT:
			img = img.transpose(_TIFF_ORIENT[orientation])
		return ImageReader._to_srgb_array(img, icc, path)

	@classmethod
	def _pil_draft(cls, path: str, max_size: int):
		"""
		JPEG умеет декодировать с уменьшением в 1/2, 1/4, 1/8 прямо в декодере.
		Для остальных форматов это полное чтение с последующим ресайзом.
		"""
		with Image.open(path) as img:
			if img.format == "JPEG":
				# draft выбирает масштаб не меньше запрошенного размера
				img.draft("RGB", (max_size, max_size))
			return ImageReader._pil_to_srgb(img, path)

	@classmethod
	def _raw_embedded(cls, path: str, max_size: int):
		"""Встроенный JPEG-эскиз камеры: декодируется заметно легче полного RAW."""
		import rawpy
		with rawpy.imread(path) as raw:
			thumb = raw.extract_thumb()

		if thumb.format != rawpy.ThumbFormat.JPEG:
			return None

		with Image.open(io.BytesIO(thumb.data)) as img:
			img.draft("RGB", (max_size, max_size))
			return ImageReader._pil_to_srgb(img, path)

	@staticmethod
	def _fit(arr: np.ndarray, max_size: int) -> np.ndarray:
		"""Гарантирует, что наибольшая сторона не больше max_size."""
		h, w = arr.shape[:2]
		if max(h, w) <= max_size:
			return arr
		scale = max_size / max(h, w)
		img = Image.fromarray(arr)
		img = img.resize(
			(max(1, round(w * scale)), max(1, round(h * scale))),
			Image.Resampling.BILINEAR,
		)
		return np.asarray(img, dtype=np.uint8)


class ImageReaderDispatcher:
	"""
	Единая точка входа. is_fast_read=True: миниатюра через ThumbReader,
	при неудаче или неподдерживаемом формате — полное чтение.
	is_fast_read=False: всегда полное чтение через ImageReader.
	"""

	@staticmethod
	def read(path: str, is_fast_read: bool, max_size: int) -> np.ndarray | None:
		if is_fast_read:
			arr = ThumbReader.read_thumb(path, max_size)
			if arr is not None:
				return arr
		return ImageReader.read_img(path)
