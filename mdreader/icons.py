from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import QFile, QIODevice, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

import mdreader.resources_rc  # noqa: F401


class IconManager:
    def __init__(self) -> None:
        self._color = "#5C6169"
        self._cache: dict[tuple[str, int, float], QIcon] = {}

    def set_color(self, color: str) -> None:
        if color != self._color:
            self._color = color
            self._cache.clear()

    def clear(self) -> None:
        self._cache.clear()

    def icon(self, name: str, size: int = 20, dpr: float = 1.0) -> QIcon:
        key = (name, size, dpr)
        if key in self._cache:
            return self._cache[key]
        file = QFile(f":/icons/{name}.svg")
        if not file.open(QIODevice.OpenModeFlag.ReadOnly):
            return QIcon()
        source = bytes(cast(Any, file.readAll())).decode("utf-8").replace("currentColor", self._color)
        renderer = QSvgRenderer(source.encode("utf-8"))
        pixmap = QPixmap(int(size * dpr), int(size * dpr))
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        icon = QIcon(pixmap)
        self._cache[key] = icon
        return icon

    @staticmethod
    def app_icon() -> QIcon:
        return QIcon(":/icons/app.svg")
