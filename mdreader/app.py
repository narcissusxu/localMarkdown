from __future__ import annotations

import ctypes
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

import mdreader.resources_rc  # noqa: F401
from mdreader import __version__
from mdreader.icons import IconManager
from mdreader.main_window import MainWindow
from mdreader.models import APP_NAME, APP_USER_MODEL_ID
from mdreader.settings import SettingsStore
from mdreader.single_instance import SingleInstance


def _set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except (AttributeError, OSError):
            pass


def _configure_logging(store: SettingsStore) -> logging.Logger:
    logger = logging.getLogger("mdreader")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger
    try:
        store.log_dir.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(
            store.log_dir / "mdreader.log", maxBytes=512 * 1024, backupCount=2, encoding="utf-8"
        )
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    return logger


def run(argv: list[str] | None = None) -> int:
    arguments = list(argv if argv is not None else sys.argv)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    _set_windows_app_id()
    app = QApplication(arguments)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setWindowIcon(IconManager.app_icon())
    store = SettingsStore()
    logger = _configure_logging(store)
    settings = store.load()
    paths = arguments[1:]
    instance = SingleInstance(lock_path=store.lock_path)
    if not instance.acquire():
        instance.send_to_primary(paths)
        return 0

    def exception_hook(exc_type, exc_value, exc_traceback) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logger.critical("未处理异常", exc_info=(exc_type, exc_value, exc_traceback))
        try:
            box = QMessageBox(
                QMessageBox.Icon.Critical,
                APP_NAME,
                f"发生未处理异常，详细信息已写入日志。\n\n{exc_value}",
            )
            box.exec()
        except Exception:
            pass

    sys.excepthook = exception_hook
    window = MainWindow(store, settings)
    instance.pathsReceived.connect(window.open_paths)
    instance.activateRequested.connect(window.show_window)
    app.aboutToQuit.connect(instance.close)
    app.aboutToQuit.connect(window.save_settings)
    if paths:
        window.open_paths(paths)
    else:
        window.ensure_document()
        window.show_window()
    if window.windowHandle():
        window.windowHandle().screenChanged.connect(lambda _screen: window._refresh_icons())
    logger.info("MdReader %s started", __version__)
    return app.exec()
