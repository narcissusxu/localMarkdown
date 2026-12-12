from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QByteArray, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from mdreader.editor import MarkdownEditor
from mdreader.file_io import get_disk_signature, read_document, save_document
from mdreader.models import LARGE_DOCUMENT_BYTES, AppSettings, DocumentState, FileReadResult, ViewMode
from mdreader.preview import PreviewBrowser, PreviewController


class DocumentWidget(QWidget):
    dirtyChanged = Signal(bool)
    statusMessage = Signal(str)
    characterCountChanged = Signal(int)
    documentReloaded = Signal()

    def __init__(self, settings: AppSettings, result: FileReadResult | None = None, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.state = result.state if result else DocumentState()
        self._loading = False
        self._view_mode = ViewMode(settings.view_mode)
        self._preview_active = True
        self._scroll_sync = settings.scroll_sync
        self._syncing_scroll = False
        self._colors: dict[str, str] | None = None
        self._deletion_acknowledged = False
        self._source_text = ""
        self._editor_text_loaded = False
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.editor = MarkdownEditor(self.splitter)
        self.preview_browser = PreviewBrowser(self.splitter)
        self.preview = PreviewController(self.preview_browser)
        self.splitter.addWidget(self.editor)
        self.splitter.addWidget(self.preview_browser)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([600, 600])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.splitter)
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.verticalScrollBar().valueChanged.connect(self._editor_scrolled)
        self.preview_browser.verticalScrollBar().valueChanged.connect(self._preview_scrolled)
        self.preview.statusMessage.connect(self.statusMessage)
        self.preview_browser.statusMessage.connect(self.statusMessage)
        self.preview.set_base_directory(self.state.path.parent if self.state.path else None)
        self.editor.set_word_wrap(settings.word_wrap)
        self._apply_read_only()
        if result:
            self._set_editor_text(result.text)
            if result.warning:
                self.statusMessage.emit(result.warning)
        else:
            self._set_editor_text("")
        self._apply_read_only()
        self.set_view_mode(ViewMode(settings.view_mode))
        self._schedule_preview(immediate=True)

    @classmethod
    def from_path(cls, path: str | Path, settings: AppSettings) -> "DocumentWidget":
        return cls(settings, read_document(path))

    def _set_editor_text(self, text: str) -> None:
        self._source_text = text
        self._loading = True
        self._editor_text_loaded = self._view_mode != ViewMode.READING
        self.editor.setPlainText(text if self._editor_text_loaded else "")
        self._loading = False
        self.state.dirty = False
        self.editor.mark_saved()
        self.characterCountChanged.emit(len(text))
        self.dirtyChanged.emit(False)

    @property
    def text(self) -> str:
        return self._source_text

    def _apply_read_only(self) -> None:
        read_only = self.state.read_only or self.state.fast_mode or self.state.is_text_only
        blocker = QSignalBlocker(self.editor)
        self.editor.setReadOnly(read_only)
        self.editor.highlighter.set_enabled(
            self._view_mode != ViewMode.READING
            and not self.state.fast_mode
            and not self.state.is_text_only
            and len(self._source_text) <= LARGE_DOCUMENT_BYTES
        )
        del blocker

    @property
    def plain_text_mode(self) -> bool:
        return self.state.fast_mode or self.state.is_text_only

    def _schedule_preview(self, immediate: bool = False) -> None:
        self.preview.set_base_directory(self.state.path.parent if self.state.path else None)
        self.preview.schedule(self._source_text, self.plain_text_mode, immediate=immediate)

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self._source_text = self.editor.toPlainText()
        if not self.state.dirty:
            self.state.dirty = True
            self.dirtyChanged.emit(True)
        self.characterCountChanged.emit(len(self._source_text))
        self._apply_read_only()
        if self._view_mode != ViewMode.EDITOR and not self.plain_text_mode:
            self._schedule_preview()

    def save(self, path: str | Path | None = None) -> Path:
        target = Path(path) if path is not None else self.state.path
        if target is None:
            raise ValueError("需要选择保存路径")
        if self.state.read_only or self.state.fast_mode or self.state.is_text_only:
            if path is None or Path(path) == self.state.path:
                raise OSError("当前文档为只读模式，请使用“另存为”保存副本")
            encoding, bom = "utf-8", False
        elif self.state.path is None or path is not None:
            encoding, bom = "utf-8", False
        else:
            encoding, bom = self.state.encoding, self.state.bom
        signature = save_document(
            target,
            self._source_text,
            encoding=encoding,
            bom=bom,
            newline=self.state.newline,
        )
        self.state.path = target
        self.state.encoding = encoding
        self.state.bom = bom
        self.state.signature = signature
        self.state.read_only = target.suffix.lower() == ".txt"
        self.state.fast_mode = False
        self.state.truncated = False
        self.state.dirty = False
        self.editor.mark_saved()
        self._apply_read_only()
        self.preview.set_base_directory(target.parent)
        self.dirtyChanged.emit(False)
        self.characterCountChanged.emit(len(self._source_text))
        self.statusMessage.emit(f"已保存：{target}")
        return target

    def check_external_change(self) -> str:
        if not self.state.path:
            return "unchanged"
        current = get_disk_signature(self.state.path)
        if current is None:
            if self._deletion_acknowledged:
                return "unchanged"
            self._deletion_acknowledged = True
            return "deleted"
        self._deletion_acknowledged = False
        if self.state.signature is not None and current != self.state.signature:
            return "modified"
        return "unchanged"

    def reload_from_disk(self) -> None:
        if not self.state.path:
            return
        result = read_document(self.state.path)
        self.state = result.state
        self._deletion_acknowledged = False
        self._set_editor_text(result.text)
        self._apply_read_only()
        self.preview.set_base_directory(self.state.path.parent if self.state.path else None)
        self._schedule_preview(immediate=True)
        self.statusMessage.emit(result.warning or "已重新加载文件")
        self.documentReloaded.emit()

    def keep_current_version(self) -> None:
        if self.state.path:
            self.state.signature = get_disk_signature(self.state.path)

    def set_view_mode(self, mode: ViewMode | str) -> None:
        previous_mode = self._view_mode
        self._view_mode = ViewMode(mode)
        should_load = self._view_mode != ViewMode.READING
        if should_load != self._editor_text_loaded:
            if not should_load and self.editor.undo_stack.count() > 0:
                should_load = True
            else:
                self._loading = True
                self.editor.setPlainText(self._source_text if should_load else "")
                self._editor_text_loaded = should_load
                self._loading = False
        self.editor.setVisible(self._view_mode != ViewMode.READING)
        self.preview_browser.setVisible(self._view_mode != ViewMode.EDITOR)
        self.preview.set_enabled(self._view_mode != ViewMode.EDITOR)
        self._apply_read_only()
        if (
            self._view_mode != ViewMode.EDITOR
            and previous_mode == ViewMode.EDITOR
            and self._preview_active
        ):
            self._schedule_preview()

    @property
    def view_mode(self) -> ViewMode:
        return self._view_mode

    def set_preview_active(self, active: bool) -> None:
        self._preview_active = active
        self.preview.set_active(active and self._view_mode != ViewMode.EDITOR)

    def release_preview(self) -> None:
        self.preview.release()

    def apply_theme(self, colors: dict[str, str]) -> None:
        self._colors = colors
        self.editor.set_theme_colors(colors, self.settings.code_font)
        self.preview.set_theme(colors, self.settings.body_font, self.settings.code_font, self.settings.font_size)

    def apply_fonts(self) -> None:
        self.editor.set_fonts(self.settings.body_font, self.settings.code_font, self.settings.font_size)
        if self._colors is not None:
            self.preview.set_theme(self._colors, self.settings.body_font, self.settings.code_font, self.settings.font_size)

    def set_word_wrap(self, enabled: bool) -> None:
        self.editor.set_word_wrap(enabled)

    def set_scroll_sync(self, enabled: bool) -> None:
        self._scroll_sync = enabled

    @staticmethod
    def _ratio(bar) -> float:
        span = bar.maximum() - bar.minimum()
        return 0.0 if span <= 0 else (bar.value() - bar.minimum()) / span

    @staticmethod
    def _set_ratio(bar, ratio: float) -> None:
        span = bar.maximum() - bar.minimum()
        if span > 0:
            bar.setValue(round(bar.minimum() + ratio * span))

    def _editor_scrolled(self) -> None:
        if not self._scroll_sync or self._syncing_scroll or self._view_mode == ViewMode.READING:
            return
        self._syncing_scroll = True
        self.preview.set_scroll_ratio(self._ratio(self.editor.verticalScrollBar()))
        self._syncing_scroll = False

    def _preview_scrolled(self) -> None:
        if not self._scroll_sync or self._syncing_scroll or self._view_mode != ViewMode.SPLIT:
            return
        self._syncing_scroll = True
        self._set_ratio(self.editor.verticalScrollBar(), self.preview.scroll_ratio())
        self._syncing_scroll = False

    def splitter_state(self) -> str:
        return bytes(cast(Any, self.splitter.saveState().toBase64())).decode("ascii")

    def restore_splitter_state(self, value: str) -> None:
        if value:
            self.splitter.restoreState(QByteArray.fromBase64(value.encode("ascii")))
