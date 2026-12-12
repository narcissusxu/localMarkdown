from mdreader.document import DocumentWidget
from mdreader.models import LARGE_DOCUMENT_BYTES, AppSettings, ViewMode


def test_external_change_can_be_reloaded_or_kept(qtbot, tmp_path):
    path = tmp_path / "note.md"
    path.write_text("first", encoding="utf-8")
    document = DocumentWidget.from_path(path, AppSettings())
    qtbot.addWidget(document)
    path.write_text("external", encoding="utf-8")
    assert document.check_external_change() == "modified"
    document.keep_current_version()
    assert document.check_external_change() == "unchanged"
    assert document.text == "first"
    path.write_text("external 2", encoding="utf-8")
    document.reload_from_disk()
    assert document.text == "external 2"
    assert not document.state.dirty


def test_reading_mode_defers_editor_text_without_losing_undo(qtbot, tmp_path):
    path = tmp_path / "large.md"
    path.write_text("source", encoding="utf-8")
    document = DocumentWidget.from_path(path, AppSettings())
    qtbot.addWidget(document)
    assert document.text == "source"
    assert not document._editor_text_loaded
    assert document.editor.toPlainText() == ""
    document.set_view_mode(ViewMode.SPLIT)
    assert document._editor_text_loaded
    assert document.editor.toPlainText() == "source"
    document.set_view_mode(ViewMode.READING)
    assert not document._editor_text_loaded
    document.set_view_mode(ViewMode.SPLIT)
    document.editor._replace_selection("edit")
    document.set_view_mode(ViewMode.READING)
    assert document._editor_text_loaded
    assert document.editor.undo_stack.canUndo()
    assert document.text == "editsource"


def test_unchanged_preview_is_not_rendered_again_when_splitting(qtbot, monkeypatch):
    document = DocumentWidget(AppSettings())
    qtbot.addWidget(document)
    calls = []
    original_schedule = document.preview.schedule

    def tracked_schedule(*args, **kwargs):
        calls.append((args, kwargs))
        return original_schedule(*args, **kwargs)

    monkeypatch.setattr(document.preview, "schedule", tracked_schedule)
    document.set_view_mode(ViewMode.SPLIT)
    assert calls == []
    document.set_view_mode(ViewMode.EDITOR)
    document.editor._replace_selection("updated")
    document.set_view_mode(ViewMode.SPLIT)
    assert len(calls) == 1
    assert calls[0][0][0] == "updated"


def test_large_editor_pauses_syntax_highlighting(qtbot):
    document = DocumentWidget(AppSettings())
    qtbot.addWidget(document)
    document.set_view_mode(ViewMode.SPLIT)
    assert document.editor.highlighter.enabled
    document.editor._replace_selection("x" * (LARGE_DOCUMENT_BYTES + 1))
    assert not document.editor.highlighter.enabled
    assert document.text == "x" * (LARGE_DOCUMENT_BYTES + 1)
    document.editor.undo()
    assert document.editor.highlighter.enabled


def test_deleted_file_keeps_buffer_and_notifies_once(qtbot, tmp_path):
    path = tmp_path / "note.md"
    path.write_text("keep me", encoding="utf-8")
    document = DocumentWidget.from_path(path, AppSettings())
    qtbot.addWidget(document)
    path.unlink()
    assert document.check_external_change() == "deleted"
    assert document.check_external_change() == "unchanged"
    assert document.text == "keep me"
