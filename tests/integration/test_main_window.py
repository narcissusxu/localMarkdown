from pathlib import Path

from mdreader.main_window import MainWindow
from mdreader.models import AppSettings, ViewMode
from mdreader.settings import SettingsStore


def test_window_view_modes_and_dirty_title(qtbot, tmp_path):
    store = SettingsStore(tmp_path)
    settings = AppSettings()
    window = MainWindow(store, settings)
    qtbot.addWidget(window)
    document = window.new_document()
    assert document.view_mode == ViewMode.SPLIT
    window.set_view_mode(ViewMode.READING)
    assert not document.editor.isVisibleTo(document)
    assert document.preview_browser.isVisibleTo(document)
    window.set_view_mode(ViewMode.EDITOR)
    assert document.editor.isVisibleTo(document)
    assert not document.preview_browser.isVisibleTo(document)
    window.set_view_mode(ViewMode.SPLIT)
    document.editor._replace_selection("changed")
    assert document.state.dirty
    assert window.tabs.tabText(window.tabs.currentIndex()).startswith("●")
    window.quitting = True
    window.tray.hide()


def test_font_families_are_loaded_on_demand(qtbot, tmp_path):
    window = MainWindow(SettingsStore(tmp_path), AppSettings())
    qtbot.addWidget(window)
    assert not window._font_families_loaded
    assert window.font_model.rowCount() == 2
    window._load_font_families()
    assert window._font_families_loaded
    assert window.font_model.rowCount() >= 2
    assert window.body_font_combo.currentText() == window.settings.body_font
    assert window.code_font_combo.currentText() == window.settings.code_font
    window.quitting = True
    window.tray.hide()


def test_open_save_round_trip_through_window(qtbot, tmp_path):
    store = SettingsStore(tmp_path / "settings")
    window = MainWindow(store, AppSettings())
    qtbot.addWidget(window)
    path = tmp_path / "中文 文档.md"
    path.write_text("# 标题\r\n\r\n正文\r\n", encoding="utf-8", newline="")
    window.open_paths([str(path)])
    document = window.current_document()
    assert document is not None
    assert document.state.newline == "\r\n"
    window.set_view_mode(ViewMode.SPLIT)
    document.editor._replace_selection("新增\n")
    assert window.save_current()
    assert path.read_bytes().decode("utf-8").count("\r\n") >= 2
    assert not document.state.dirty
    window.quitting = True
    window.tray.hide()
