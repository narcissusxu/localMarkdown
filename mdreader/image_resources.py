from __future__ import annotations

import logging
import math
import os
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPen

_MAX_PIXELS = 16 * 1024 * 1024
_MAX_DIMENSION = 8192
_MAX_FILE_BYTES = 64 * 1024 * 1024
_MAX_CACHE_ITEMS = 32
_MAX_CACHE_BYTES = 256 * 1024 * 1024

logger = logging.getLogger("mdreader.images")


class ImageResourceCache:
    def __init__(self) -> None:
        self._cache: OrderedDict[tuple[str, int, int, int, float], QImage] = OrderedDict()
        self._cache_bytes = 0

    def load(self, url: QUrl, max_width: int, dpr: float) -> QImage:
        width = max(1, int(max_width))
        ratio = float(dpr) if math.isfinite(dpr) and dpr > 0 else 1.0
        ratio = min(ratio, 4.0)
        raw_url = url.toString(QUrl.ComponentFormattingOption.FullyDecoded)
        scheme = url.scheme().lower()
        if scheme == "file":
            local_file = url.toLocalFile()
        elif not scheme or (len(scheme) == 1 and raw_url[1:3] == ":/"):
            # QTextDocument 会把 file:///C:/... 转换成 c:/... 再请求资源。
            local_file = raw_url
        else:
            return self._placeholder(ratio)
        try:
            if not local_file:
                return self._placeholder(ratio)
            path = Path(local_file).resolve()
            stat = path.stat()
            if not path.is_file() or stat.st_size > _MAX_FILE_BYTES:
                return self._placeholder(ratio)
            key = (
                os.path.normcase(str(path)),
                stat.st_mtime_ns,
                stat.st_size,
                width,
                ratio,
            )
        except (OSError, ValueError, RuntimeError):
            return self._placeholder(ratio)

        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached

        image = self._read_image(path, width, ratio)
        if image.isNull():
            return self._placeholder(ratio)
        self._cache[key] = image
        self._cache_bytes += image.sizeInBytes()
        self._cache.move_to_end(key)
        while len(self._cache) > _MAX_CACHE_ITEMS or self._cache_bytes > _MAX_CACHE_BYTES:
            _, removed = self._cache.popitem(last=False)
            self._cache_bytes -= removed.sizeInBytes()
        return image

    def clear(self) -> None:
        self._cache.clear()
        self._cache_bytes = 0

    def _read_image(self, path: Path, max_width: int, dpr: float) -> QImage:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        source_size = reader.size()
        if not source_size.isValid():
            logger.warning("无法识别图片 %s：%s", path, reader.errorString())
            return QImage()
        bounded = _bounded_size(source_size.width(), source_size.height(), source_size.width())
        if bounded != source_size:
            reader.setScaledSize(bounded)
        image = reader.read()
        if image.isNull() or image.width() <= 0 or image.height() <= 0:
            logger.warning("无法解码图片 %s：%s", path, reader.errorString())
            return QImage()

        logical_width = min(max_width, image.width())
        target_width = max(1, round(logical_width * dpr))
        target = _bounded_size(image.width(), image.height(), target_width)
        if target != image.size():
            image = image.scaled(
                target,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        image.setDevicePixelRatio(dpr)
        return image

    @staticmethod
    def _placeholder(dpr: float) -> QImage:
        side = max(16, round(32 * dpr))
        image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("#f0f0f0"))
        painter = QPainter(image)
        painter.setPen(QPen(QColor("#888888"), max(1, round(dpr))))
        painter.drawRect(0, 0, side - 1, side - 1)
        painter.drawLine(0, 0, side - 1, side - 1)
        painter.drawLine(side - 1, 0, 0, side - 1)
        painter.end()
        image.setDevicePixelRatio(dpr)
        return image


def _bounded_size(width: int, height: int, target_width: int) -> QSize:
    if width <= 0 or height <= 0:
        return QSize()
    scale = min(
        target_width / width,
        _MAX_DIMENSION / width,
        _MAX_DIMENSION / height,
        math.sqrt(_MAX_PIXELS / (width * height)),
    )
    scale = max(scale, min(1.0 / width, 1.0 / height))
    return QSize(
        max(1, math.floor(width * scale)),
        max(1, math.floor(height * scale)),
    )
