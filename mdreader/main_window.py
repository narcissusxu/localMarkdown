from __future__ import annotations

import gc
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QByteArray, QSignalBlocker, QStringListModel, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QFontDatabase, QPixmapCache
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSpinBox,
    QSystemTrayIcon,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from mdreader.document import DocumentWidget
from mdreader.icons import IconManager
from mdreader.models import (
    APP_NAME,
    MARKDOWN_EXTENSIONS,
    SUPPORTED_EXTENSIONS,
    AppSettings,
    ThemeMode,
    ViewMode,
)
from mdreader.settings import SettingsStore
from mdreader.theme import LIGHT, apply_application_theme
from mdreader.windows_integration import (
    register_default_handler,
    unregister_default_handler,
)


class _FontComboBox(QComboBox):
    def __init__(self, load_families, parent=None) -> None:
        super().__init__(parent)
        self._load_families = load_families

    def showPopup(self) -> None:  # noqa: N802
        self._load_families()
        super().showPopup()


class MainWindow(QMainWindow):
    def __init__(self, settings_store: SettingsStore, settings: AppSettings) -> None:
        super().__init__()
        self.settings_store = settings_store
        self.settings = settings
        self.colors = dict(LIGHT)
        self.icon_manager = IconManager()
        self.quitting = False
        self._external_dialog_open = False
        self._actions: dict[str, QAction] = {}
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.setMinimumSize(720, 420)
        self.resize(1180, 760)
        self._create_actions()
        self._create_menus_and_toolbar()
        self._create_central_ui()
        self._create_tray()
        self.external_timer = QTimer(self)
        self.external_timer.setInterval(2000)
        self.external_timer.timeout.connect(self._check_external_changes)
        self.external_timer.start()
        self._restore_window_settings()
        self.apply_theme()
        app = QApplication.instance()
        if isinstance(app, QApplication):
            style_hints = app.styleHints()
            if hasattr(style_hints, "colorSchemeChanged"):
                style_hints.colorSchemeChanged.connect(self._system_theme_changed)

    def _create_actions(self) -> None:
        definitions = [
            ("new", "新建", "Ctrl+N", self.new_document),
            ("open", "打开", "Ctrl+O", self.open_dialog),
            ("save", "保存", "Ctrl+S", self.save_current),
            ("save_as", "另存为", "Ctrl+Shift+S", lambda: self.save_current(True)),
            ("reading", "阅读模式", "", lambda: self.set_view_mode(ViewMode.READING)),
            ("split", "编辑 + 预览", "Ctrl+E", lambda: self.set_view_mode(ViewMode.SPLIT)),
            ("editor", "纯编辑", "Ctrl+Shift+E", lambda: self.set_view_mode(ViewMode.EDITOR)),
            ("hide", "隐藏到托盘", "Ctrl+H", self.hide_to_tray),
        ]
        for name, text, shortcut, slot in definitions:
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(slot)
            self._actions[name] = action
        self.view_group = QActionGroup(self)
        self.view_group.setExclusive(True)
        for name in ("reading", "split", "editor"):
            action = self._actions[name]
            action.setCheckable(True)
            self.view_group.addAction(action)
        self._actions["reading"].setChecked(True)
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        self.theme_actions: dict[str, QAction] = {}
        for mode, label in (
            (ThemeMode.SYSTEM.value, "跟随系统"),
            (ThemeMode.LIGHT.value, "日间模式"),
            (ThemeMode.DARK.value, "夜间模式"),
        ):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(self.settings.theme_mode == mode)
            action.triggered.connect(lambda checked=False, value=mode: self.set_theme_mode(value))
            self.theme_group.addAction(action)
            self.theme_actions[mode] = action

    def _create_menus_and_toolbar(self) -> None:
        file_menu = self.menuBar().addMenu("文件")
        for name in ("new", "open", "save", "save_as"):
            file_menu.addAction(self._actions[name])
        self.recent_menu = file_menu.addMenu("最近文件")
        self.recent_menu.aboutToShow.connect(self._populate_recent_files)
        file_menu.addSeparator()
        exit_action = QAction("退出", self)
        exit_action.triggered.connect(self.request_quit)
        file_menu.addAction(exit_action)
        view_menu = self.menuBar().addMenu("视图")
        for name in ("reading", "split", "editor"):
            view_menu.addAction(self._actions[name])
        view_menu.addAction(self._actions["hide"])
        theme_menu = view_menu.addMenu("主题")
        for action in self.theme_actions.values():
            theme_menu.addAction(action)
        settings_menu = self.menuBar().addMenu("设置")
        register_action = QAction("设为默认 .md 阅读器", self)
        register_action.triggered.connect(self.register_default_reader)
        settings_menu.addAction(register_action)
        unregister_action = QAction("取消文件关联", self)
        unregister_action.triggered.connect(self.unregister_default_reader)
        settings_menu.addAction(unregister_action)
        settings_menu.addSeparator()
        clear_action = QAction("清除配置", self)
        clear_action.triggered.connect(self.clear_configuration)
        settings_menu.addAction(clear_action)
        toolbar = QToolBar("常用工具", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(toolbar)
        for name in ("new", "open", "save"):
            toolbar.addAction(self._actions[name])
        toolbar.addSeparator()
        for name in ("reading", "split", "editor"):
            toolbar.addAction(self._actions[name])

    def _create_central_ui(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.tabs = QTabWidget(self)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._current_tab_changed)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        layout.addWidget(self.tabs, 1)
        bottom = QFrame(self)
        bottom.setObjectName("bottomBar")
        bar = QHBoxLayout(bottom)
        bar.setContentsMargins(9, 5, 9, 5)
        bar.setSpacing(6)
        initial_families = list(dict.fromkeys((self.settings.body_font, self.settings.code_font)))
        self.font_model = QStringListModel(initial_families, self)
        self._font_families_loaded = False
        bar.addWidget(self._secondary_label("正文"))
        self.body_font_combo = _FontComboBox(self._load_font_families, self)
        self.body_font_combo.setModel(self.font_model)
        self.body_font_combo.setCurrentText(self.settings.body_font)
        self.body_font_combo.setMaximumWidth(190)
        self.body_font_combo.currentTextChanged.connect(self._body_font_changed)
        bar.addWidget(self.body_font_combo)
        bar.addWidget(self._secondary_label("代码"))
        self.code_font_combo = _FontComboBox(self._load_font_families, self)
        self.code_font_combo.setModel(self.font_model)
        self.code_font_combo.setCurrentText(self.settings.code_font)
        self.code_font_combo.setMaximumWidth(150)
        self.code_font_combo.currentTextChanged.connect(self._code_font_changed)
        bar.addWidget(self.code_font_combo)
        self.font_size_spin = QSpinBox(self)
        self.font_size_spin.setRange(10, 28)
        self.font_size_spin.setValue(self.settings.font_size)
        self.font_size_spin.setSuffix(" pt")
        self.font_size_spin.valueChanged.connect(self._font_size_changed)
        bar.addWidget(self.font_size_spin)
        self.theme_button = QToolButton(self)
        self.theme_button.setText("主题")
        theme_menu = QMenu(self.theme_button)
        for action in self.theme_actions.values():
            theme_menu.addAction(action)
        self.theme_button.setMenu(theme_menu)
        self.theme_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        bar.addWidget(self.theme_button)
        self.wrap_button = QToolButton(self)
        self.wrap_button.setText("自动换行")
        self.wrap_button.setCheckable(True)
        self.wrap_button.setChecked(self.settings.word_wrap)
        self.wrap_button.toggled.connect(self._word_wrap_changed)
        bar.addWidget(self.wrap_button)
        self.sync_button = QToolButton(self)
        self.sync_button.setText("同步滚动")
        self.sync_button.setCheckable(True)
        self.sync_button.setChecked(self.settings.scroll_sync)
        self.sync_button.toggled.connect(self._scroll_sync_changed)
        bar.addWidget(self.sync_button)
        bar.addStretch(1)
        self.count_label = self._secondary_label("字数 0")
        bar.addWidget(self.count_label)
        self.status_label = self._secondary_label("就绪")
        self.status_label.setMaximumWidth(360)
        bar.addWidget(self.status_label)
        layout.addWidget(bottom)
        self.setCentralWidget(central)
        for key, sequence, slot in (
            ("zoom_in", "Ctrl+=", lambda: self.font_size_spin.stepUp()),
            ("zoom_out", "Ctrl+-", lambda: self.font_size_spin.stepDown()),
            ("zoom_reset", "Ctrl+0", lambda: self.font_size_spin.setValue(13)),
        ):
            action = QAction(self)
            action.setShortcut(sequence)
            action.triggered.connect(slot)
            self.addAction(action)
            self._actions[key] = action

    def _secondary_label(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("secondaryLabel")
        return label

    def _create_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.icon_manager.app_icon(), self)
        self.tray.setToolTip("MdReader")
        menu = QMenu(self)
        show_action = menu.addAction("显示", self.show_window)
        hide_action = menu.addAction("隐藏", self.hide_to_tray)
        menu.addSeparator()
        exit_action = menu.addAction("退出", self.request_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_window()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            else None
        )
        self.tray.show()

    def _restore_window_settings(self) -> None:
        if self.settings.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(self.settings.window_geometry.encode("ascii")))

    def _refresh_icons(self) -> None:
        dpr = self.devicePixelRatioF()
        icon_names = {
            "new": "new",
            "open": "open",
            "save": "save",
            "save_as": "save",
            "reading": "eye",
            "split": "edit",
            "editor": "edit",
            "hide": "hide",
        }
        for name, icon_name in icon_names.items():
            self._actions[name].setIcon(self.icon_manager.icon(icon_name, 20, dpr))
        self.theme_button.setIcon(
            self.icon_manager.icon("moon" if self.colors["base"] == "#1C1D1F" else "sun", 20, dpr)
        )
        self.setWindowIcon(self.icon_manager.app_icon())

    def current_document(self) -> DocumentWidget | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, DocumentWidget) else None

    def add_document(self, document: DocumentWidget, mode: ViewMode) -> DocumentWidget:
        index = self.tabs.addTab(document, document.state.display_name)
        document.dirtyChanged.connect(lambda _=False, doc=document: self._refresh_document_tab(doc))
        document.characterCountChanged.connect(self._character_count_changed)
        document.statusMessage.connect(self.show_status)
        document.documentReloaded.connect(lambda doc=document: self._refresh_document_tab(doc))
        document.apply_theme(self.colors)
        document.apply_fonts()
        document.set_scroll_sync(self.settings.scroll_sync)
        document.set_word_wrap(self.settings.word_wrap)
        document.restore_splitter_state(self.settings.splitter_state)
        self.tabs.setCurrentIndex(index)
        self.set_view_mode(mode)
        self._refresh_document_tab(document)
        return document

    def new_document(self) -> DocumentWidget:
        return self.add_document(DocumentWidget(self.settings), ViewMode.SPLIT)

    def open_dialog(self) -> None:
        directory = str(Path.home())
        current = self.current_document()
        if current and current.state.path:
            directory = str(current.state.path.parent)
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "打开 Markdown 文件",
            directory,
            "Markdown 文件 (*.md *.markdown *.mdown *.txt);;所有文件 (*)",
        )
        self.open_paths(paths)

    def open_paths(self, paths: list[str]) -> None:
        for raw_path in paths:
            path = Path(raw_path).expanduser()
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                self.show_status(f"不支持的文件类型：{path.name}")
                continue
            existing = self._find_open_document(path)
            if existing is not None:
                self.tabs.setCurrentWidget(existing)
                continue
            try:
                document = DocumentWidget.from_path(path, self.settings)
            except (OSError, UnicodeError) as exc:
                QMessageBox.critical(self, "无法打开文件", f"{path}\n\n{exc}")
                continue
            self.add_document(document, ViewMode.READING)
            self._add_recent_file(path)
        if paths:
            self.show_window()

    def _find_open_document(self, path: Path) -> DocumentWidget | None:
        target = path.resolve(strict=False)
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget) and document.state.path:
                if document.state.path.resolve(strict=False) == target:
                    return document
        return None

    def ensure_document(self) -> None:
        if self.tabs.count() == 0:
            self.new_document()

    def save_current(self, save_as: bool = False) -> bool:
        document = self.current_document()
        return self._save_document(document, save_as) if document else False

    def _save_document(self, document: DocumentWidget, save_as: bool) -> bool:
        target: str | None = None
        if save_as or document.state.path is None:
            initial = str(document.state.path or (Path.home() / "未命名.md"))
            target, _ = QFileDialog.getSaveFileName(
                self,
                "另存为" if save_as else "保存 Markdown 文件",
                initial,
                "Markdown 文件 (*.md);;Markdown 文件 (*.markdown *.mdown);;所有文件 (*)",
            )
            if not target:
                return False
            if not Path(target).suffix:
                target += ".md"
        try:
            saved = document.save(target)
        except (OSError, UnicodeError, ValueError) as exc:
            if not save_as:
                answer = QMessageBox.question(
                    self,
                    "保存失败",
                    f"无法保存文件：\n{document.state.path or '未命名'}\n\n{exc}\n\n是否另存为？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if answer == QMessageBox.StandardButton.Yes:
                    return self._save_document(document, True)
            else:
                QMessageBox.critical(self, "保存失败", str(exc))
            return False
        self._add_recent_file(saved)
        self._refresh_document_tab(document)
        return True

    def _confirm_document(self, document: DocumentWidget, hiding: bool = False) -> bool:
        if not document.state.dirty:
            return True
        self.tabs.setCurrentWidget(document)
        extra = "\n选择“不保存”不会清空托盘会话中的编辑内容。" if hiding else ""
        answer = QMessageBox.warning(
            self,
            "未保存的修改",
            f"{document.state.display_name} 有未保存修改。{extra}",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self._save_document(document, False)
        return True

    def close_tab(self, index: int) -> bool:
        document = self.tabs.widget(index)
        if not isinstance(document, DocumentWidget) or not self._confirm_document(document):
            return False
        document.set_preview_active(False)
        document.release_preview()
        self.tabs.removeTab(index)
        document.deleteLater()
        if self.tabs.count() == 0:
            self.setWindowTitle(APP_NAME)
            self.count_label.setText("字数 0")
        return True

    def _refresh_document_tab(self, document: DocumentWidget) -> None:
        index = self.tabs.indexOf(document)
        if index < 0:
            return
        prefix = "● " if document.state.dirty else ""
        self.tabs.setTabText(index, prefix + document.state.display_name)
        self.tabs.setTabToolTip(index, str(document.state.path or "未保存的新文档"))
        if document is self.current_document():
            self.setWindowTitle(f"{prefix}{document.state.display_name} — {APP_NAME}")
            self.count_label.setText(f"字数 {len(document.text):,}")

    def _current_tab_changed(self) -> None:
        current = self.current_document()
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget):
                document.set_preview_active(document is current and self.isVisible())
        if current:
            self.view_group.actions()[list(ViewMode).index(current.view_mode)].setChecked(True)
            self._refresh_document_tab(current)
        else:
            self.setWindowTitle(APP_NAME)

    def _character_count_changed(self, count: int) -> None:
        document = self.sender()
        if document is self.current_document():
            self.count_label.setText(f"字数 {count:,}")

    def set_view_mode(self, mode: ViewMode | str) -> None:
        mode = ViewMode(mode)
        self.settings.view_mode = mode.value
        {"reading": self._actions["reading"], "split": self._actions["split"], "editor": self._actions["editor"]}[mode.value].setChecked(True)
        current = self.current_document()
        if current:
            current.set_view_mode(mode)
            current.restore_splitter_state(self.settings.splitter_state)
        self.save_settings()

    def set_theme_mode(self, mode: str) -> None:
        self.settings.theme_mode = mode
        self.theme_actions[mode].setChecked(True)
        self.apply_theme()
        self.save_settings()

    def apply_theme(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            self.colors = apply_application_theme(app, self.settings)
        self.icon_manager.set_color(self.colors["secondary"])
        self._refresh_icons()
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget):
                document.apply_theme(self.colors)
                document.apply_fonts()

    def _system_theme_changed(self) -> None:
        if self.settings.theme_mode == ThemeMode.SYSTEM.value:
            self.apply_theme()

    def _load_font_families(self) -> None:
        if self._font_families_loaded:
            return
        self._font_families_loaded = True
        body_font = self.settings.body_font
        code_font = self.settings.code_font
        families = list(QFontDatabase.families())
        for family in (code_font, body_font):
            if family not in families:
                families.insert(0, family)
        blockers = [QSignalBlocker(self.body_font_combo), QSignalBlocker(self.code_font_combo)]
        self.font_model.setStringList(families)
        self.body_font_combo.setCurrentText(body_font)
        self.code_font_combo.setCurrentText(code_font)
        del blockers

    def _body_font_changed(self, family: str) -> None:
        self.settings.body_font = family
        self._apply_fonts_to_documents()

    def _code_font_changed(self, family: str) -> None:
        self.settings.code_font = family
        self._apply_fonts_to_documents()

    def _font_size_changed(self, size: int) -> None:
        self.settings.font_size = size
        self._apply_fonts_to_documents()

    def _apply_fonts_to_documents(self) -> None:
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget):
                document.apply_fonts()
        self.save_settings()

    def _word_wrap_changed(self, enabled: bool) -> None:
        self.settings.word_wrap = enabled
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget):
                document.set_word_wrap(enabled)
        self.save_settings()

    def _scroll_sync_changed(self, enabled: bool) -> None:
        self.settings.scroll_sync = enabled
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget):
                document.set_scroll_sync(enabled)
        self.save_settings()

    def _add_recent_file(self, path: Path) -> None:
        value = str(path.resolve(strict=False))
        self.settings.recent_files = [value] + [item for item in self.settings.recent_files if item != value]
        self.settings.recent_files = self.settings.recent_files[:10]
        self.save_settings()

    def _populate_recent_files(self) -> None:
        self.recent_menu.clear()
        existing = [item for item in self.settings.recent_files if Path(item).exists()][:10]
        self.settings.recent_files = existing
        if not existing:
            action = self.recent_menu.addAction("（无）")
            action.setEnabled(False)
            return
        for item in existing:
            action = self.recent_menu.addAction(item)
            action.triggered.connect(lambda checked=False, path=item: self.open_paths([path]))

    def _check_external_changes(self) -> None:
        if self._external_dialog_open or not self.isVisible():
            return
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if not isinstance(document, DocumentWidget):
                continue
            change = document.check_external_change()
            if change == "unchanged":
                continue
            self._external_dialog_open = True
            try:
                if change == "deleted":
                    QMessageBox.warning(self, "文件已删除", f"{document.state.path}\n\n文件已在外部删除，当前编辑内容已保留。")
                else:
                    warning = "\n重新加载会覆盖当前未保存内容。" if document.state.dirty else ""
                    answer = QMessageBox.question(
                        self,
                        "文件已在外部修改",
                        f"{document.state.path}\n\n是否重新加载？{warning}",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    )
                    if answer == QMessageBox.StandardButton.Yes:
                        document.reload_from_disk()
                    else:
                        document.keep_current_version()
            finally:
                self._external_dialog_open = False
            break

    def show_status(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setToolTip(message)

    def show_window(self) -> None:
        was_visible = self.isVisible()
        self.setVisible(True)
        if self.settings.window_maximized:
            self.showMaximized()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()
        current = self.current_document()
        if current:
            current.set_preview_active(True)
            if not was_visible:
                current.apply_theme(self.colors)
        self.external_timer.start()

    def hide_to_tray(self) -> None:
        self.save_settings()
        self.external_timer.stop()
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget):
                document.set_preview_active(False)
                document.release_preview()
        QPixmapCache.clear()
        self.icon_manager.clear()
        gc.collect()
        self.hide()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.quitting:
            event.accept()
            return
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget) and not self._confirm_document(document, hiding=True):
                event.ignore()
                return
        self.hide_to_tray()
        event.ignore()

    def request_quit(self) -> None:
        if self.quitting:
            return
        for index in range(self.tabs.count()):
            document = self.tabs.widget(index)
            if isinstance(document, DocumentWidget) and not self._confirm_document(document):
                return
        self.quitting = True
        self.settings.window_maximized = self.isMaximized()
        self.save_settings()
        self.external_timer.stop()
        self.tray.hide()
        QApplication.quit()

    def save_settings(self) -> None:
        if hasattr(self, "tabs") and self.isVisible():
            self.settings.window_maximized = self.isMaximized()
            if not self.isMaximized():
                self.settings.window_geometry = bytes(cast(Any, self.saveGeometry().toBase64())).decode("ascii")
            current = self.current_document()
            if current:
                self.settings.splitter_state = current.splitter_state()
        try:
            self.settings_store.save(self.settings)
        except OSError as exc:
            if hasattr(self, "status_label"):
                self.show_status(f"配置保存失败：{exc}")

    def register_default_reader(self) -> None:
        result = register_default_handler()
        self.settings.default_handler_registered = result.success
        self.save_settings()
        QMessageBox.information(self, "默认阅读器", result.message)

    def unregister_default_reader(self) -> None:
        result = unregister_default_handler()
        self.settings.default_handler_registered = False
        self.save_settings()
        QMessageBox.information(self, "取消文件关联", result.message)

    def clear_configuration(self) -> None:
        answer = QMessageBox.question(self, "清除配置", "恢复默认设置并清除最近文件记录？文件关联不会改变。")
        if answer != QMessageBox.StandardButton.Yes:
            return
        fresh = self.settings_store.clear()
        self.settings.__dict__.update(fresh.__dict__)
        for combo, value in ((self.body_font_combo, self.settings.body_font), (self.code_font_combo, self.settings.code_font)):
            with QSignalBlocker(combo):
                combo.setCurrentText(value)
        with QSignalBlocker(self.font_size_spin):
            self.font_size_spin.setValue(self.settings.font_size)
        with QSignalBlocker(self.wrap_button):
            self.wrap_button.setChecked(self.settings.word_wrap)
        with QSignalBlocker(self.sync_button):
            self.sync_button.setChecked(self.settings.scroll_sync)
        self.theme_actions[self.settings.theme_mode].setChecked(True)
        self.apply_theme()
        self.save_settings()
        self.show_status("配置已恢复默认值")

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() and any(
            url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in SUPPORTED_EXTENSIONS
            for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        self.open_paths(paths)
        event.acceptProposedAction()
