from PySide6.QtGui import QGuiApplication, QInputMethodEvent

from mdreader.editor import MarkdownEditor


def test_edit_undo_redo_and_clean_state(qtbot):
    editor = MarkdownEditor()
    qtbot.addWidget(editor)
    editor._replace_selection("a", merge_id=1)
    editor._replace_selection("b", merge_id=1)
    assert editor.toPlainText() == "ab"
    assert editor.undo_stack.count() == 1
    editor.undo()
    assert editor.toPlainText() == ""
    editor.redo()
    assert editor.toPlainText() == "ab"
    editor.undo_stack.setClean()
    assert editor.undo_stack.isClean()


def test_undo_stack_is_limited_to_200(qtbot):
    editor = MarkdownEditor()
    qtbot.addWidget(editor)
    for _ in range(205):
        editor._replace_selection("\n")
    assert editor.undo_stack.count() == 200
    for _ in range(200):
        editor.undo()
    assert not editor.undo_stack.canUndo()
    assert editor.toPlainText() == "\n" * 5


def test_plain_text_load_clears_undo_history(qtbot):
    editor = MarkdownEditor()
    qtbot.addWidget(editor)
    editor._replace_selection("content")
    assert editor.undo_stack.canUndo()
    editor.setPlainText("loaded")
    assert not editor.undo_stack.canUndo()
    assert editor.toPlainText() == "loaded"


def test_ime_commit_clears_pinyin_preedit(qtbot):
    editor = MarkdownEditor()
    qtbot.addWidget(editor)
    editor.resize(400, 200)
    editor.show()

    QGuiApplication.sendEvent(editor, QInputMethodEvent("ni'hao", []))
    layout = editor.document().firstBlock().layout()
    assert layout is not None
    assert layout.preeditAreaText() == "ni'hao"
    assert editor.toPlainText() == ""

    commit = QInputMethodEvent("", [])
    commit.setCommitString("你好")
    QGuiApplication.sendEvent(editor, commit)
    layout = editor.document().firstBlock().layout()
    assert layout is not None
    assert layout.preeditAreaText() == ""
    assert editor.toPlainText() == "你好"
    assert editor.undo_stack.canUndo()
    editor.undo()
    assert editor.toPlainText() == ""
