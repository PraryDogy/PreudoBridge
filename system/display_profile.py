# system/display_profile.py
import ctypes
import ctypes.util
import io
import os
import threading

import numpy as np
from PIL import Image, ImageCms

P3_FALLBACK = "/System/Library/ColorSync/Profiles/Display P3.icc"


def _load_frameworks():
	cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics"))
	cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))

	cg.CGMainDisplayID.restype = ctypes.c_uint32
	cg.CGDisplayCopyColorSpace.restype = ctypes.c_void_p
	cg.CGDisplayCopyColorSpace.argtypes = [ctypes.c_uint32]
	cg.CGColorSpaceCopyICCData.restype = ctypes.c_void_p
	cg.CGColorSpaceCopyICCData.argtypes = [ctypes.c_void_p]

	cf.CFDataGetLength.restype = ctypes.c_long
	cf.CFDataGetLength.argtypes = [ctypes.c_void_p]
	cf.CFDataGetBytePtr.restype = ctypes.c_void_p
	cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
	cf.CFRelease.argtypes = [ctypes.c_void_p]
	return cg, cf


def _read_main_display_icc() -> bytes | None:
	try:
		cg, cf = _load_frameworks()
	except (OSError, TypeError):
		return None

	space = cg.CGDisplayCopyColorSpace(cg.CGMainDisplayID())
	if not space:
		return None
	try:
		data = cg.CGColorSpaceCopyICCData(space)
		if not data:
			return None
		try:
			length = cf.CFDataGetLength(data)
			ptr = cf.CFDataGetBytePtr(data)
			return ctypes.string_at(ptr, length)
		finally:
			cf.CFRelease(data)
	finally:
		cf.CFRelease(space)


def _read_fallback_icc() -> bytes | None:
	if os.path.exists(P3_FALLBACK):
		with open(P3_FALLBACK, "rb") as f:
			return f.read()
	return None


class DisplayColor:
	"""sRGB -> профиль экрана. Трансформация строится один раз и применяется к каждому кадру."""

	def __init__(self):
		self._srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
		self._transform: ImageCms.ImageCmsTransform | None = None
		self.source = "none"
		self.refresh()

	def refresh(self):
		"""Вызывать при смене монитора. Старая трансформация живёт, пока её кто-то держит."""
		icc = _read_main_display_icc()
		if icc:
			self.source = "coregraphics"
		else:
			icc = _read_fallback_icc()
			self.source = "fallback" if icc else "none"

		transform = None
		if icc:
			dst = ImageCms.ImageCmsProfile(io.BytesIO(icc))
			transform = ImageCms.buildTransform(self._srgb, dst, "RGB", "RGB")
		# одно присваивание ссылки: читатели видят либо старую трансформацию, либо новую
		self._transform = transform

	def srgb_to_display(self, arr: np.ndarray) -> np.ndarray:
		"""uint8 RGB в sRGB -> uint8 RGB в профиле экрана. Без профиля массив не меняется."""
		t = self._transform
		if t is None or arr.ndim != 3 or arr.shape[2] != 3:
			return arr
		out = ImageCms.applyTransform(Image.fromarray(arr), t)
		return np.asarray(out, dtype=np.uint8)


_display: DisplayColor | None = None
_display_lock = threading.Lock()


def get_display_color() -> DisplayColor:
	"""Ленивый синглтон. Профиль читается при первом использовании, а не при импорте,
	поэтому дочерние процессы, которым это не нужно, CoreGraphics не трогают."""
	global _display
	if _display is None:
		with _display_lock:
			if _display is None:
				_display = DisplayColor()
	return _display


def display_refresh():
	"""Вызывать при смене экрана (подписка в WinMain на изменение экранов)."""
	if _display is not None:
		_display.refresh()