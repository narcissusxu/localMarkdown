from __future__ import annotations

import gc
import html
import time
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QObject, QRect, QSignalBlocker, QTimer, QUrl, Signal, Qt
from PySide6.QtGui import (
    QClipboard,
    QColor,
    QDesktopServices,
    QMouseEvent,
    QPainter,
    QTextBlock,
    QTextCursor,
    QTextDocument,
    QTextFrame,
)
from PySide6.QtWidgets import QApplication, QPushButton, QTextBrowser, QWidget
from shiboken6 import isValid

from mdreader.image_resources import ImageResourceCache
from mdreader.models import LARGE_DOCUMENT_BYTES
from mdreader.theme import is_dark_colors, preview_stylesheet


_PAGE_CHUNKS = 3

if TYPE_CHECKING:
    from mdreader.markdown_render import MarkdownRenderer, RenderedChunk


@dataclass
class _LargeRenderJob:
    text: str
    generation: int
    started: float
    ratio: float
    steps: Generator[None, None, None]


class _CopyButton(QPushButton):
    """浮在代码块右上角的复制按钮。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(56, 24)
        self.setText("复制")
        self._copied = False
        self._reset_timer = QTimer(self)
        self._reset_timer.setSingleShot(True)
        self._reset_timer.setInterval(1500)
        self._reset_timer.timeout.connect(self._restore)
        self._apply_style()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            "QPushButton {"
            "  background: rgba(255,255,255,0.92);"
            "  color: #333;"
            "  border: 1px solid #ddd;"
            "  border-radius: 4px;"
            "  padding: 0px 6px;"
            "  font-size: 11px;"
            "}"
            "QPushButton:hover {"
            "  background: #fff;"
            "  border-color: #999;"
            "}"
        )

    def mark_copied(self) -> None:
        self._copied = True
        self.setText("已复制 ✓")
        self.setStyleSheet(
            "QPushButton {"
            "  background: rgba(220,255,220,0.92);"
            "  color: #2a6e2a;"
            "  border: 1px solid #7ac97a;"
            "  border-radius: 4px;"
            "  padding: 0px 6px;"
            "  font-size: 11px;"
            "}"
        )
        self._reset_timer.start()

    def _restore(self) -> None:
        self._copied = False
        self.setText("复制")
        self._apply_style()


class PreviewBrowser(QTextBrowser):
    statusMessage = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.setReadOnly(True)
        self.image_cache = ImageResourceCache()
        self.anchorClicked.connect(self._open_anchor)
        # 代码块复制功能
        self._code_blocks: dict[str, str] = {}
        self._current_anchor: str | None = None
        self._copy_btn: _CopyButton = _CopyButton(self)
        self._copy_btn.hide()
        self._copy_btn.clicked.connect(self._copy_current_code)
        # 暗色主题时切换按钮样式
        self._dark_mode = False

    def set_code_blocks(self, blocks: dict[str, str]) -> None:
        """每次渲染完成后由 PreviewController 注入锚点→源码映射。"""
        self._code_blocks = dict(blocks)
        self._hide_copy_button()

    def set_copy_button_dark(self, dark: bool) -> None:
        self._dark_mode = dark
        # 按钮样式在 _CopyButton 内部硬编码浅色风格，主题切换时重建
        if self._copy_btn is not None:
            self._copy_btn.setStyleSheet(self._copy_btn.styleSheet())

    def loadResource(self, type: int, name: QUrl | str):  # noqa: N802
        if not isinstance(name, QUrl):
            name = QUrl(name)
        if type == QTextDocument.ResourceType.ImageResource:
            return self.image_cache.load(name, max(160, self.viewport().width()), self.devicePixelRatioF())
        return super().loadResource(type, name)

    def _open_anchor(self, url: QUrl) -> None:
        scheme = url.scheme().lower()
        if scheme in {"http", "https"}:
            QDesktopServices.openUrl(url)
        elif url.toString().startswith("#"):
            self.scrollToAnchor(url.fragment())
        elif scheme:
            self.statusMessage.emit("已阻止不安全的外部链接")

    def release_resources(self) -> None:
        self.image_cache.clear()
        self.document().clear()
        self._code_blocks = {}
        self._hide_copy_button()

    # -------- 代码块复制按钮 --------

    def mouseMoveEvent(self, ev: QMouseEvent) -> None:  # noqa: N802
        super().mouseMoveEvent(ev)
        self._update_copy_button(ev.pos())

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._hide_copy_button()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if self._current_anchor is not None:
            self._show_copy_button_for(self._current_anchor)

    def _hide_copy_button(self) -> None:
        self._current_anchor = None
        if self._copy_btn is not None:
            self._copy_btn.hide()

    def _update_copy_button(self, view_pos) -> None:
        if not self._code_blocks or self.document() is None or self.document().isEmpty():
            self._hide_copy_button()
            return
        cursor = self.cursorForPosition(view_pos)
        anchor = self._find_anchor_at(cursor)
        if anchor is None:
            self._hide_copy_button()
            return
        if self._current_anchor != anchor:
            self._show_copy_button_for(anchor)
        else:
            self._reposition_copy_button(anchor)

    def _find_anchor_at(self, cursor) -> str | None:
        """从 cursor 所在 block 向上向下找最近的带锚点且覆盖当前光标位置的代码块起点。"""
        doc = self.document()
        if doc is None:
            return None
        block = cursor.block()
        if not block.isValid():
            return None
        current_pos = cursor.position()
        # 先找当前 block 自身有没有锚点
        anchor = self._anchor_of_block(block)
        if anchor and anchor in self._code_blocks:
            return anchor
        # 向下收集连续的 pre block（背景色有效且不是黑色），找到第一个带锚点的
        anchor = self._scan_down_for_anchor(block, current_pos)
        if anchor is not None:
            return anchor
        # 向上也看看（pre 起点可能在当前 block 之上）
        return self._scan_up_for_anchor(block, current_pos)

    @staticmethod
    def _anchor_of_block(block) -> str | None:
        for frag_it in block.begin():
            names = frag_it.fragment().charFormat().anchorNames()
            for name in names:
                if name.startswith("cb-"):
                    return name
            break
        return None

    @staticmethod
    def _is_code_block(block) -> bool:
        """代码块内的 block：背景色有效且不是 Qt 默认黑色。"""
        bg = block.blockFormat().background().color()
        return bg.isValid() and bg.red() != 0 and bg.green() != 0 and bg.blue() != 0

    def _scan_down_for_anchor(self, start_block, current_pos: int) -> str | None:
        block = start_block.next()
        while block.isValid():
            if not self._is_code_block(block):
                return None
            anchor = self._anchor_of_block(block)
            if anchor is not None and anchor in self._code_blocks:
                return anchor
            block = block.next()
        return None

    def _scan_up_for_anchor(self, start_block, current_pos: int) -> str | None:
        """向上找到代码块起点（第一个带锚点的 block）。"""
        cur = start_block
        while cur.isValid() and self._is_code_block(cur):
            anchor = self._anchor_of_block(cur)
            if anchor is not None and anchor in self._code_blocks:
                return anchor
            cur = cur.previous()
        return None

    def _code_block_range(self, anchor: str) -> tuple[int, int, int] | None:
        """根据锚点找代码块的文档 position range：返回 (start_pos, end_pos, top_block_number)。"""
        doc = self.document()
        if doc is None:
            return None
        anchor_block: QTextBlock | None = None
        frame: QTextFrame | None = doc.rootFrame()
        if frame is None:
            return None
        # 遍历 rootFrame 下的所有 block
        it = frame.begin()
        while not it.atEnd():
            block = it.currentBlock()
            if block.isValid():
                names = []
                frag_it = block.begin()
                while frag_it != block.end():
                    names = frag_it.fragment().charFormat().anchorNames()
                    break
                if anchor in names:
                    anchor_block = block
                    break
            it += 1
        if anchor_block is None:
            return None
        start_pos = anchor_block.position()
        block = anchor_block.next()
        end_pos = anchor_block.position() + anchor_block.length()
        while block.isValid() and self._is_code_block(block):
            end_pos = block.position() + block.length()
            block = block.next()
        return (start_pos, end_pos, anchor_block.blockNumber())

    def _show_copy_button_for(self, anchor: str) -> None:
        if anchor not in self._code_blocks:
            self._hide_copy_button()
            return
        self._current_anchor = anchor
        self._reposition_copy_button(anchor)
        self._copy_btn.show()
        self._copy_btn.raise_()

    def _reposition_copy_button(self, anchor: str) -> None:
        rng = self._code_block_range(anchor)
        if rng is None:
            return
        start_pos, end_pos, _ = rng
        cursor = self.textCursor()
        # 用一个临时 cursor 拿到代码块首尾在 viewport 中的坐标
        start_cursor = self.textCursor()
        start_cursor.setPosition(start_pos)
        end_cursor = self.textCursor()
        end_cursor.setPosition(max(start_pos + 1, end_pos - 1))
        start_rect = self.cursorRect(start_cursor)
        end_rect = self.cursorRect(end_cursor)
        # 代码块整体矩形：y 范围从 start 到 end，x 取最左和最右
        top = start_rect.top()
        bottom = end_rect.bottom()
        # 先估算一个宽度：用整个 start_rect 的宽度作为近似
        width_guess = max(start_rect.width(), 200)
        right = start_rect.left() + width_guess
        block_rect = QRect(start_rect.left(), top, width_guess, bottom - top)
        btn_size = self._copy_btn.size()
        # 定位到右上角，加一点 margin
        x = block_rect.right() - btn_size.width() - 8
        y = block_rect.top() + 8
        # 限制在 viewport 内
        if x < 4:
            x = 4
        if y < 4:
            y = 4
        self._copy_btn.move(int(x), int(y))

    def _copy_current_code(self) -> None:
        if self._current_anchor is None or self._current_anchor not in self._code_blocks:
            return
        QApplication.clipboard().setText(self._code_blocks[self._current_anchor])
        self._copy_btn.mark_copied()


class PreviewController(QObject):
    statusMessage = Signal(str)
    renderFinished = Signal()

    def __init__(self, browser: PreviewBrowser) -> None:
        super().__init__(browser)
        self.browser = browser
        self.renderer: MarkdownRenderer | None = None
        self.base_dir: Path | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._render_pending)
        self._pending_text = ""
        self._pending_plain = False
        self._dirty = False
        self._active = True
        self._enabled = True
        self._generation = 0
        self._last_render_ms = 0.0
        self._last_text: str | None = None
        self._last_plain = False
        self._chunks: list[RenderedChunk] = []
        self._chunk_ranges: list[tuple[int, int]] = []
        self._large_job: _LargeRenderJob | None = None
        self._colors: dict[str, str] | None = None
        self._paged = False
        self._paging = False
        self._loaded_start = 0
        self._pending_native_ratio: float | None = None
        self._code_blocks: dict[str, str] = {}
        self.browser.verticalScrollBar().valueChanged.connect(self._page_visible_chunks)
        self._body_font = "Microsoft YaHei UI"
        self._code_font = "Consolas"
        self._font_size = 13

    @property
    def last_render_ms(self) -> float:
        return self._last_render_ms

    def _get_renderer(self) -> MarkdownRenderer:
        if self.renderer is None:
            from mdreader.markdown_render import MarkdownRenderer

            self.renderer = MarkdownRenderer(dark=is_dark_colors(self._colors) if self._colors else False)
        return self.renderer

    def set_base_directory(self, path: Path | None) -> None:
        self.base_dir = path
        self._dirty = True

    def set_active(self, active: bool) -> None:
        self._active = active
        if not active:
            self._timer.stop()
            self._generation += 1
            self._cancel_large_job()
        elif self._dirty and self._enabled:
            self.schedule(self._pending_text, self._pending_plain)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled:
            self._timer.stop()
            self._generation += 1
            self._cancel_large_job()

    def set_theme(self, colors: dict[str, str], body_font: str, code_font: str, font_size: int) -> None:
        self._colors = colors
        self._body_font = body_font
        self._code_font = code_font
        self._font_size = font_size
        if self.renderer is not None:
            self.renderer.set_dark(is_dark_colors(colors))
        self.browser.document().setDefaultStyleSheet(
            preview_stylesheet(colors, body_font, code_font, font_size)
        )
        font = self.browser.font()
        font.setFamily(body_font)
        font.setPointSize(font_size)
        self.browser.setFont(font)
        if self._last_text is not None:
            self._pending_text = self._last_text
            self._pending_plain = self._last_plain
            self._dirty = True
            self.schedule(self._pending_text, self._pending_plain, immediate=True)

    def schedule(self, text: str, plain_text: bool = False, immediate: bool = False) -> None:
        self._pending_text = text
        self._pending_plain = plain_text
        self._dirty = True
        if not self._active or not self._enabled:
            return
        self._timer.stop()
        self._generation += 1
        self._cancel_large_job()
        if immediate:
            self._render_pending()
        else:
            delay = 800 if self._last_render_ms > 100 else 300
            self._timer.start(delay)

    def _render_pending(self) -> None:
        if not self._active or not self._enabled or not self._dirty:
            return
        generation = self._generation
        text = self._pending_text
        plain = self._pending_plain
        ratio = self.scroll_ratio()
        started = time.perf_counter()
        renderer = self._get_renderer() if text and not plain else None
        if renderer is not None and len(text.encode("utf-8")) > LARGE_DOCUMENT_BYTES:
            self._start_large_job(text, generation, ratio, started)
            return
        try:
            if plain or renderer is None:
                fragment = f"<pre>{html.escape(text)}</pre>"
                self._code_blocks = {}
            else:
                fragment = renderer.render(text, self.base_dir)
                self._code_blocks = dict(renderer.code_blocks)
            self._render_small(fragment)
            self.browser.set_code_blocks(self._code_blocks)
        except Exception as exc:
            self._render_small(f"<pre>{html.escape(text)}</pre>")
            self.browser.set_code_blocks({})
            self._code_blocks = {}
            self.statusMessage.emit(f"渲染异常，已回退为纯文本：{exc}")
        self._finish_render(text, plain, ratio, started)

    def _finish_render(self, text: str, plain: bool, ratio: float, started: float) -> None:
        self._last_text = text
        self._last_plain = plain
        self._dirty = False
        self._last_render_ms = (time.perf_counter() - started) * 1000
        if self._paged:
            gc.collect()
        QTimer.singleShot(0, lambda: self._restore_scroll_if_valid(ratio))
        self.renderFinished.emit()

    def _render_small(self, fragment: str) -> None:
        document = self.browser.document()
        self._paged = False
        self._loaded_start = 0
        document.setHtml(f"<html><body>{fragment}</body></html>")
        self._chunks = []
        self._chunk_ranges = []

    def _start_large_job(
        self, text: str, generation: int, ratio: float, started: float
    ) -> None:
        self._cancel_large_job()
        job = _LargeRenderJob(
            text=text,
            generation=generation,
            started=started,
            ratio=ratio,
            steps=self._large_steps(text, generation, ratio),
        )
        self._large_job = job
        QTimer.singleShot(0, self._advance_large_job)

    def _advance_large_job(self) -> None:
        job = self._large_job
        if job is None or job.generation != self._generation:
            return
        try:
            next(job.steps)
        except StopIteration:
            self._large_job = None
            self._finish_render(job.text, False, job.ratio, job.started)
        except Exception as exc:
            self._large_job = None
            self._render_small(f"<pre>{html.escape(job.text)}</pre>")
            self.statusMessage.emit(f"渲染异常，已回退为纯文本：{exc}")
            self._finish_render(job.text, False, job.ratio, job.started)
        else:
            if self._large_job is job:
                QTimer.singleShot(0, self._advance_large_job)

    def _large_steps(
        self, text: str, generation: int, ratio: float
    ) -> Generator[None, None, None]:
        chunks: list[RenderedChunk] = []
        renderer = self._get_renderer()
        for chunk in renderer.iter_render_chunks(text, self.base_dir):
            if generation != self._generation:
                return
            chunks.append(chunk)
            yield

        if generation != self._generation or not chunks:
            return
        # 合并所有 chunk 的代码块（每页最多 3 个 chunk 驻留，但锚点 id 全局稳定）
        merged: dict[str, str] = {}
        for chunk in chunks:
            merged.update(chunk.code_blocks)
        self._code_blocks = merged
        if not self._chunks or len(chunks) != len(self._chunks):
            center = round(ratio * (len(chunks) - 1))
            self._load_window(chunks, center - _PAGE_CHUNKS // 2, ratio)
            self.browser.set_code_blocks(self._code_blocks)
            return

        document = self.browser.document()
        old_chunks = self._chunks
        self._chunks = chunks
        for index in range(len(chunks) - 1, -1, -1):
            if generation != self._generation:
                return
            new_chunk = chunks[index]
            old_chunk = old_chunks[index]
            if new_chunk.source_hash == old_chunk.source_hash and new_chunk.html == old_chunk.html:
                continue
            local_index = index - self._loaded_start
            if 0 <= local_index < len(self._chunk_ranges):
                start, end = self._chunk_ranges[local_index]
                cursor = QTextCursor(document)
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertHtml(new_chunk.html)
                new_end = cursor.position()
                delta = new_end - end
                self._chunk_ranges[local_index] = (start, new_end)
                for later in range(local_index + 1, len(self._chunk_ranges)):
                    later_start, later_end = self._chunk_ranges[later]
                    self._chunk_ranges[later] = (later_start + delta, later_end + delta)
            yield

    def _load_window(self, chunks: list[RenderedChunk], start: int, ratio: float) -> None:
        self._paging = True
        try:
            self._paged = True
            start = max(0, min(start, len(chunks) - _PAGE_CHUNKS))
            selected = chunks[start : start + _PAGE_CHUNKS]
            document = self.browser.document()
            self.browser.image_cache.clear()
            document.clear()
            self._chunks = chunks
            self._loaded_start = start
            self._chunk_ranges = []
            cursor = QTextCursor(document)
            cursor.beginEditBlock()
            try:
                for index, chunk in enumerate(selected):
                    chunk_start = cursor.position()
                    cursor.insertHtml(chunk.html)
                    chunk_end = cursor.position()
                    self._chunk_ranges.append((chunk_start, chunk_end))
                    if index < len(selected) - 1:
                        cursor.insertBlock()
            finally:
                cursor.endEditBlock()
            local_span = max(1, len(selected) - 1)
            global_span = max(1, len(chunks) - 1)
            local_ratio = (ratio * global_span - start) / local_span
            self._pending_native_ratio = max(0.0, min(1.0, local_ratio))
            QTimer.singleShot(0, self._restore_pending_native_ratio)
        finally:
            self._paging = False

    def _page_visible_chunks(self) -> None:
        if not self._paged or self._paging or self._large_job is not None or not self._chunks:
            return
        ratio = self._native_ratio()
        loaded_end = self._loaded_start + len(self._chunk_ranges)
        if ratio >= 0.85 and loaded_end < len(self._chunks):
            self._load_window(self._chunks, self._loaded_start + 1, self.scroll_ratio())
        elif ratio <= 0.15 and self._loaded_start > 0:
            self._load_window(self._chunks, self._loaded_start - 1, self.scroll_ratio())

    def _restore_pending_native_ratio(self) -> None:
        if self._pending_native_ratio is None or not isValid(self.browser):
            return
        ratio = self._pending_native_ratio
        self._pending_native_ratio = None
        self._set_native_ratio(ratio)

    def _cancel_large_job(self) -> None:
        job = self._large_job
        self._large_job = None
        if job is not None:
            job.steps.close()

    def _native_ratio(self) -> float:
        bar = self.browser.verticalScrollBar()
        maximum = bar.maximum() - bar.minimum()
        return 0.0 if maximum <= 0 else (bar.value() - bar.minimum()) / maximum

    def _set_native_ratio(self, ratio: float) -> None:
        bar = self.browser.verticalScrollBar()
        maximum = bar.maximum() - bar.minimum()
        if maximum > 0:
            blocker = QSignalBlocker(bar)
            bar.setValue(round(bar.minimum() + max(0.0, min(1.0, ratio)) * maximum))
            del blocker

    def scroll_ratio(self) -> float:
        if self._paged and len(self._chunks) > 1 and self._chunk_ranges:
            global_position = self._loaded_start + self._native_ratio() * (len(self._chunk_ranges) - 1)
            return max(0.0, min(1.0, global_position / (len(self._chunks) - 1)))
        return self._native_ratio()

    def _restore_scroll_if_valid(self, ratio: float) -> None:
        if isValid(self) and isValid(self.browser):
            self.set_scroll_ratio(ratio)

    def set_scroll_ratio(self, ratio: float) -> None:
        ratio = max(0.0, min(1.0, ratio))
        if not self._paged or not self._chunks:
            self._set_native_ratio(ratio)
            return
        target = ratio * (len(self._chunks) - 1)
        loaded_end = self._loaded_start + len(self._chunk_ranges) - 1
        if not self._chunk_ranges or target < self._loaded_start or target > loaded_end:
            self._load_window(self._chunks, round(target) - _PAGE_CHUNKS // 2, ratio)
            return
        local_span = max(1, len(self._chunk_ranges) - 1)
        self._set_native_ratio((target - self._loaded_start) / local_span)

    def release(self) -> None:
        self._timer.stop()
        self._generation += 1
        self._cancel_large_job()
        self._chunks = []
        self._chunk_ranges = []
        self._paged = False
        self._loaded_start = 0
        self._pending_native_ratio = None
        self._last_text = None
        self._dirty = True
        self._code_blocks = {}
        self.browser.release_resources()
