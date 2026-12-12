from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import QEvent, QRect, QSignalBlocker, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QDropEvent,
    QFont,
    QFontMetricsF,
    QInputMethodEvent,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QResizeEvent,
    QTextCursor,
    QTextFormat,
    QTextOption,
)
from PySide6.QtWidgets import QApplication, QMenu, QPlainTextEdit, QTextEdit, QWidget
from PySide6.QtGui import QUndoCommand, QUndoStack

from mdreader.highlighter import MarkdownHighlighter


class LineNumberArea(QWidget):
    def __init__(self, editor: "MarkdownEditor") -> None:
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event) -> None:  # noqa: N802
        self.editor.paint_line_numbers(event)


class EditCommand(QUndoCommand):
    def __init__(self, editor: "MarkdownEditor", start: int, removed: str, added: str, merge_id: int = 0) -> None:
        super().__init__("输入" if added else "删除")
        self.editor = editor
        self.start = start
        self.removed = removed
        self.added = added
        self.merge_id = merge_id

    def id(self) -> int:
        return self.merge_id

    def _replace(self, length: int, text: str) -> None:
        document = self.editor.document()
        cursor = QTextCursor(document)
        cursor.setPosition(self.start)
        if length:
            cursor.setPosition(self.start + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(text)
        cursor.setPosition(self.start + len(text))
        self.editor.setTextCursor(cursor)

    def redo(self) -> None:
        self._replace(len(self.removed), self.added)

    def undo(self) -> None:
        self._replace(len(self.added), self.removed)

    def mergeWith(self, other: QUndoCommand) -> bool:  # noqa: N802
        if not isinstance(other, EditCommand) or self.merge_id == 0 or self.id() != other.id():
            return False
        if self.removed or other.removed or not self.added or not other.added:
            return False
        if "\n" in self.added or "\n" in other.added:
            return False
        if other.start != self.start + len(self.added):
            return False
        self.added += other.added
        return True


class MarkdownEditor(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setUndoRedoEnabled(False)
        self.undo_stack = QUndoStack(self)
        self.undo_stack.setUndoLimit(200)
        self.line_number_area = LineNumberArea(self)
        self._line_color = QColor("#5C6169")
        self._line_background = QColor("#F2F1ED")
        self._current_line = QColor("#F2F1ED")
        self.setTabChangesFocus(False)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.highlighter = MarkdownHighlighter(self.document())
        self.blockCountChanged.connect(self._update_line_number_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self._update_line_number_width()
        self._highlight_current_line()

    def setPlainText(self, text: str) -> None:  # noqa: N802
        super().setPlainText(text)
        self.undo_stack.clear()
        self.undo_stack.setClean()
        self._highlight_current_line()

    def mark_saved(self) -> None:
        self.undo_stack.setClean()

    def set_theme_colors(self, colors: dict[str, str], code_font: str = "Consolas") -> None:
        self._line_color = QColor(colors["secondary"])
        self._line_background = QColor(colors["base"])
        self._current_line = QColor(colors["code"])
        blocker = QSignalBlocker(self)
        self.highlighter.set_theme(colors, code_font)
        del blocker
        self.line_number_area.update()
        self._highlight_current_line()

    def set_fonts(self, body_font: str, code_font: str, size: int) -> None:
        font = QFont(body_font)
        font.setPointSize(size)
        self.setFont(font)
        metrics = QFontMetricsF(font)
        self.setTabStopDistance(max(1.0, 4 * metrics.horizontalAdvance(" ")))
        blocker = QSignalBlocker(self)
        self.highlighter.set_theme(self.highlighter.colors, code_font)
        del blocker
        self._update_line_number_width()

    def set_word_wrap(self, enabled: bool) -> None:
        self.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if enabled else QPlainTextEdit.LineWrapMode.NoWrap
        )

    def line_number_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_number_width(self) -> None:
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_width()

    def resizeEvent(self, e: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(e)
        contents = self.contentsRect()
        self.line_number_area.setGeometry(QRect(contents.left(), contents.top(), self.line_number_width(), contents.height()))

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), self._line_background)
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        painter.setPen(self._line_color)
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(0, top, self.line_number_area.width() - 6, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, str(number + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            number += 1

    def _highlight_current_line(self) -> None:
        if self.isReadOnly():
            self.setExtraSelections([])
            return
        selection = cast(Any, QTextEdit.ExtraSelection())
        selection.format.setBackground(self._current_line)
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])

    def _selected_range(self) -> tuple[int, int, str]:
        cursor = self.textCursor()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        return start, end, cursor.selectedText().replace("\u2029", "\n")

    def _replace_range(self, start: int, end: int, text: str, merge_id: int = 0) -> None:
        cursor = self.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        removed = cursor.selectedText().replace("\u2029", "\n")
        if not removed and not text:
            return
        self.undo_stack.push(EditCommand(self, start, removed, text, merge_id))

    def _replace_selection(self, text: str, merge_id: int = 0) -> None:
        start, end, _ = self._selected_range()
        self._replace_range(start, end, text, merge_id)

    def undo(self) -> None:
        self.undo_stack.undo()

    def redo(self) -> None:
        self.undo_stack.redo()

    def cut(self) -> None:
        if self.isReadOnly() or not self.textCursor().hasSelection():
            return
        self.copy()
        self._replace_selection("")

    def paste(self) -> None:
        if not self.isReadOnly():
            self.insertFromMimeData(QApplication.clipboard().mimeData())

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if self.isReadOnly() or source is None or not source.hasText():
            return
        self._replace_selection(source.text())

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        if e.matches(QKeySequence.StandardKey.Undo):
            self.undo()
            return
        if e.matches(QKeySequence.StandardKey.Redo):
            self.redo()
            return
        if e.matches(QKeySequence.StandardKey.Copy):
            self.copy()
            return
        if e.matches(QKeySequence.StandardKey.Cut):
            self.cut()
            return
        if e.matches(QKeySequence.StandardKey.Paste):
            self.paste()
            return
        if self.isReadOnly():
            super().keyPressEvent(e)
            return
        key = e.key()
        if key == Qt.Key.Key_Tab:
            self._replace_selection("    ")
            return
        if key == Qt.Key.Key_Backtab:
            cursor = self.textCursor()
            position = cursor.position()
            block = cursor.block()
            column = position - block.position()
            count = min(4, column)
            text = block.text()
            spaces = 0
            while spaces < count and text[column - spaces - 1] == " ":
                spaces += 1
            if spaces:
                self._replace_range(position - spaces, position, "")
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._replace_selection("\n")
            return
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            start, end, _ = self._selected_range()
            if start == end:
                if key == Qt.Key.Key_Backspace and start > 0:
                    start -= 1
                elif key == Qt.Key.Key_Delete and end < len(self.toPlainText()):
                    end += 1
                else:
                    return
            self._replace_range(start, end, "")
            return
        text = e.text()
        if text and text.isprintable():
            self._replace_selection(text, merge_id=1)
            return
        super().keyPressEvent(e)

    def inputMethodEvent(self, e: QInputMethodEvent) -> None:  # noqa: N802  # pyright: ignore[reportIncompatibleMethodOverride]
        commit = e.commitString()
        if not commit:
            super().inputMethodEvent(e)
            return
        # 先让 Qt 清空预编辑串（拼音），再经自定义撤销栈写入提交文本，
        # 否则拼音与中文会同时残留在编辑区并导致光标错位。
        super().inputMethodEvent(QInputMethodEvent())
        if not self.isReadOnly():
            self._replace_selection(commit)
        e.accept()

    def dropEvent(self, e: QDropEvent) -> None:  # noqa: N802
        if self.isReadOnly() or not e.mimeData().hasText():
            e.ignore()
            return
        cursor = self.cursorForPosition(e.position().toPoint())
        self.setTextCursor(cursor)
        self._replace_selection(e.mimeData().text())
        e.acceptProposedAction()

    def contextMenuEvent(self, e: QContextMenuEvent) -> None:  # noqa: N802
        menu = QMenu(self)
        undo_action = menu.addAction("撤销")
        undo_action.triggered.connect(self.undo)
        undo_action.setEnabled(self.undo_stack.canUndo() and not self.isReadOnly())
        redo_action = menu.addAction("重做")
        redo_action.triggered.connect(self.redo)
        redo_action.setEnabled(self.undo_stack.canRedo() and not self.isReadOnly())
        menu.addSeparator()
        cut_action = menu.addAction("剪切")
        cut_action.triggered.connect(self.cut)
        cut_action.setEnabled(self.textCursor().hasSelection() and not self.isReadOnly())
        copy_action = menu.addAction("复制")
        copy_action.triggered.connect(self.copy)
        copy_action.setEnabled(self.textCursor().hasSelection())
        paste_action = menu.addAction("粘贴")
        paste_action.triggered.connect(self.paste)
        paste_action.setEnabled(not self.isReadOnly() and QApplication.clipboard().mimeData().hasText())
        menu.exec(e.globalPos())
