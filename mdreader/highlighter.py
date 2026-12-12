from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from mdreader.models import MAX_LINE_LENGTH


class MarkdownHighlighter(QSyntaxHighlighter):
    def __init__(self, document, code_font: str = "Consolas") -> None:
        super().__init__(document)
        self.code_font = code_font
        self.colors = {
            "text": "#1F2328",
            "secondary": "#5C6169",
            "accent": "#8A6E4B",
            "code": "#F2F1ED",
        }
        self.enabled = True
        self._make_formats()

    def _make_formats(self) -> None:
        self.heading_format = QTextCharFormat()
        self.heading_format.setForeground(QColor(self.colors["accent"]))
        self.heading_format.setFontWeight(QFont.Weight.Bold)
        self.code_format = QTextCharFormat()
        self.code_format.setForeground(QColor(self.colors["text"]))
        self.code_format.setBackground(QColor(self.colors["code"]))
        self.code_format.setFontFamily(self.code_font)
        self.emphasis_format = QTextCharFormat()
        self.emphasis_format.setFontItalic(True)
        self.emphasis_format.setForeground(QColor(self.colors["secondary"]))
        self.strong_format = QTextCharFormat()
        self.strong_format.setFontWeight(QFont.Weight.Bold)
        self.link_format = QTextCharFormat()
        self.link_format.setForeground(QColor(self.colors["accent"]))
        self.link_format.setFontUnderline(True)
        self.secondary_format = QTextCharFormat()
        self.secondary_format.setForeground(QColor(self.colors["secondary"]))
        self.strike_format = QTextCharFormat()
        self.strike_format.setFontStrikeOut(True)
        self.strike_format.setForeground(QColor(self.colors["secondary"]))

    def set_theme(self, colors: dict[str, str], code_font: str | None = None) -> None:
        self.colors = colors
        if code_font:
            self.code_font = code_font
        self._make_formats()
        self.rehighlight()

    def set_enabled(self, enabled: bool) -> None:
        if self.enabled == enabled:
            return
        self.enabled = enabled
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        if not self.enabled:
            return
        if len(text) > MAX_LINE_LENGTH:
            self.setFormat(0, len(text), self.secondary_format)
            return
        stripped = text.lstrip()
        fence = re.match(r"^(```|~~~)", stripped)
        if self.previousBlockState() == 1:
            self.setFormat(0, len(text), self.code_format)
            self.setCurrentBlockState(0 if fence else 1)
            return
        if fence:
            self.setFormat(0, len(text), self.code_format)
            self.setCurrentBlockState(1)
            return
        self.setCurrentBlockState(0)
        if re.match(r"^ {0,3}#{1,6}\s+", text):
            self.setFormat(0, len(text), self.heading_format)
        elif re.match(r"^\s*>", text):
            self.setFormat(0, len(text), self.secondary_format)
        elif re.match(r"^\s*([-*+] |\d+[.)] )", text):
            marker = re.match(r"^\s*([-*+]|\d+[.)])", text)
            if marker:
                self.setFormat(marker.start(1), len(marker.group(1)), self.heading_format)
        elif re.match(r"^\s*((\*\s*){3,}|(-\s*){3,}|(_\s*){3,})$", text):
            self.setFormat(0, len(text), self.secondary_format)
        self._apply_pattern(r"`[^`\n]+`", text, self.code_format)
        self._apply_pattern(r"\[[^\]]+\]\([^)]+\)", text, self.link_format)
        self._apply_pattern(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", text, self.strong_format)
        self._apply_pattern(r"(?<!\*)\*([^*\n]+)\*(?!\*)|(?<!_)_([^_\n]+)_(?!_)", text, self.emphasis_format)
        self._apply_pattern(r"~~([^~\n]+)~~", text, self.strike_format)

    def _apply_pattern(self, pattern: str, text: str, format_: QTextCharFormat) -> None:
        for match in re.finditer(pattern, text):
            self.setFormat(match.start(), match.end() - match.start(), format_)
