from __future__ import annotations

import ctypes
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from mdreader.models import APP_NAME, APP_USER_MODEL_ID

try:
    import winreg
except ImportError:  # pragma: no cover - Windows supplies winreg
    winreg = None  # type: ignore[assignment]


PROG_ID = "MdReader.md"
CLASSES_ROOT = r"Software\Classes"
MD_KEY = rf"{CLASSES_ROOT}\.md"
PROG_ID_KEY = rf"{CLASSES_ROOT}\{PROG_ID}"
USER_CHOICE_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.md\UserChoice"
)
THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
MARKDOWN_EXTENSION_KEYS = {
    ".md": MD_KEY,
    ".markdown": rf"{CLASSES_ROOT}\.markdown",
    ".mdown": rf"{CLASSES_ROOT}\.mdown",
}


@dataclass(frozen=True)
class RegistrationResult:
    success: bool
    needs_user_action: bool
    message: str


def quote_open_command(path: str | os.PathLike[str]) -> str:
    """Return the Windows open command without reparsing a command line."""
    executable = os.fspath(path)
    if not executable or '"' in executable:
        raise ValueError("可执行文件路径为空或包含非法引号")
    return f'"{executable}" "%1"'


def resolve_executable(path: str | os.PathLike[str] | None = None) -> str:
    """Validate the packaged executable; an explicit path is a test seam."""
    if path is None:
        if not getattr(sys, "frozen", False):
            raise RuntimeError("开发环境不会写入文件关联，请先使用 PyInstaller 打包 MdReader.exe")
        candidate = sys.executable
    else:
        candidate = os.fspath(path)
    if not candidate:
        raise ValueError("可执行文件路径为空")

    executable = Path(candidate).expanduser()
    if not executable.is_absolute():
        raise ValueError(f"可执行文件必须使用绝对路径：{candidate}")
    executable = executable.resolve(strict=False)
    if executable.suffix.lower() != ".exe":
        raise ValueError(f"文件关联只能指向打包后的 .exe：{executable}")
    if any(part.upper().startswith("_MEI") for part in executable.parts):
        raise ValueError(f"拒绝注册 PyInstaller 临时解包路径：{executable}")

    blocked_directories: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        blocked_directories.append(Path(meipass))
    blocked_directories.append(Path(tempfile.gettempdir()))
    for variable in ("TEMP", "TMP"):
        value = os.environ.get(variable)
        if value:
            blocked_directories.append(Path(value))
    for directory in blocked_directories:
        resolved_directory = directory.resolve(strict=False)
        if executable == resolved_directory or resolved_directory in executable.parents:
            raise ValueError(f"拒绝注册临时目录中的可执行文件：{executable}")
    return str(executable)


def _registry_unavailable() -> RegistrationResult:
    return RegistrationResult(False, False, "文件关联仅支持 Windows，当前系统未进行修改")


def _ensure_mutable_key(path: str) -> None:
    parts = path.replace("/", "\\").split("\\")
    if any(part.casefold() == "userchoice" for part in parts):
        raise RuntimeError(f"受 Windows 保护，禁止写入或删除 HKCU\\{path}")


def _read_value(path: str, name: str = "") -> Any:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ) as key:
            value, _value_type = winreg.QueryValueEx(key, name)
            return value
    except FileNotFoundError:
        return None
    except OSError as exc:
        display_name = name or "(默认)"
        raise OSError(
            f"无法读取注册表 HKCU\\{path} 的值 {display_name}：{exc}"
        ) from exc


def _set_value(path: str, name: str, value: Any, value_type: int | None = None) -> None:
    _ensure_mutable_key(path)
    if winreg is None:
        raise RuntimeError(f"无法写入 HKCU\\{path}：当前系统没有 winreg")
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
            winreg.SetValueEx(
                key,
                name,
                0,
                winreg.REG_SZ if value_type is None else value_type,
                value,
            )
    except OSError as exc:
        display_name = name or "(默认)"
        raise RuntimeError(
            f"无法写入注册表 HKCU\\{path} 的值 {display_name}：{exc}"
        ) from exc


def _delete_value(path: str, name: str) -> None:
    _ensure_mutable_key(path)
    if winreg is None:
        raise RuntimeError(f"无法删除 HKCU\\{path}：当前系统没有 winreg")
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE
        ) as key:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
    except FileNotFoundError:
        return
    except OSError as exc:
        display_name = name or "(默认)"
        raise RuntimeError(
            f"无法删除注册表 HKCU\\{path} 的值 {display_name}：{exc}"
        ) from exc


def _delete_tree(path: str) -> None:
    _ensure_mutable_key(path)
    if winreg is None:
        raise RuntimeError(f"无法删除 HKCU\\{path}：当前系统没有 winreg")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ) as key:
            subkey_count = winreg.QueryInfoKey(key)[0]
            subkeys = [winreg.EnumKey(key, index) for index in range(subkey_count)]
        for subkey in subkeys:
            _delete_tree(rf"{path}\{subkey}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise RuntimeError(f"无法删除注册表项 HKCU\\{path}：{exc}") from exc


def _current_default() -> str | None:
    user_choice = _read_value(USER_CHOICE_KEY, "ProgId")
    if isinstance(user_choice, str) and user_choice:
        return user_choice
    legacy_default = _read_value(MD_KEY, "")
    if isinstance(legacy_default, str) and legacy_default:
        return legacy_default
    return None


def system_uses_light_theme() -> bool:
    if sys.platform != "win32" or winreg is None:
        return True
    try:
        value = _read_value(THEME_KEY, "AppsUseLightTheme")
    except OSError:
        return True
    return bool(value) if isinstance(value, int) else True


def is_default_handler() -> bool:
    if sys.platform != "win32" or winreg is None:
        return False
    try:
        return _current_default() == PROG_ID
    except OSError:
        return False


def open_default_apps_settings() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(QDesktopServices.openUrl(QUrl("ms-settings:defaultapps")))
    except (OSError, RuntimeError):
        return False


def _notify_association_changed() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except (AttributeError, OSError):
        pass


def register_default_handler() -> RegistrationResult:
    if sys.platform != "win32" or winreg is None:
        return _registry_unavailable()
    try:
        executable = resolve_executable()
        for key_path in MARKDOWN_EXTENSION_KEYS.values():
            _set_value(rf"{key_path}\OpenWithProgids", PROG_ID, b"", winreg.REG_NONE)
        _set_value(MD_KEY, "", PROG_ID)

        _set_value(PROG_ID_KEY, "", "Markdown 文档")
        _set_value(rf"{PROG_ID_KEY}\shell\open", "FriendlyAppName", APP_NAME)
        _set_value(rf"{PROG_ID_KEY}\DefaultIcon", "", f'"{executable}",0')
        _set_value(
            rf"{PROG_ID_KEY}\shell\open\command",
            "",
            quote_open_command(executable),
        )
        _set_value(
            rf"{PROG_ID_KEY}\Application",
            "AppUserModelID",
            APP_USER_MODEL_ID,
        )
        _notify_association_changed()
        effective_default = _current_default()
    except (OSError, RuntimeError, ValueError) as exc:
        return RegistrationResult(False, False, f"注册文件关联失败：{exc}")

    if effective_default == PROG_ID:
        return RegistrationResult(True, False, "MdReader 已注册并设为 .md 默认阅读器。")

    opened = open_default_apps_settings()
    settings_message = (
        "已打开 Windows“默认应用”设置。"
        if opened
        else "请手动打开 Windows“默认应用”设置。"
    )
    return RegistrationResult(
        True,
        True,
        "MdReader 的打开方式已注册，但 .md 当前仍由其他程序处理。"
        f"{settings_message}请将 .md → MdReader 设为新默认；MdReader 不会修改受保护的 UserChoice。",
    )


def unregister_default_handler() -> RegistrationResult:
    if sys.platform != "win32" or winreg is None:
        return _registry_unavailable()
    try:
        for key_path in MARKDOWN_EXTENSION_KEYS.values():
            _delete_value(rf"{key_path}\OpenWithProgids", PROG_ID)
        if _read_value(MD_KEY, "") == PROG_ID:
            _delete_value(MD_KEY, "")
        _delete_tree(PROG_ID_KEY)
        _notify_association_changed()
        protected_choice = _read_value(USER_CHOICE_KEY, "ProgId")
    except (OSError, RuntimeError) as exc:
        return RegistrationResult(False, False, f"取消文件关联失败：{exc}")

    if protected_choice == PROG_ID:
        opened = open_default_apps_settings()
        settings_message = (
            "已打开 Windows“默认应用”设置，请为 .md 选择其他程序。"
            if opened
            else "请在 Windows“默认应用”设置中为 .md 选择其他程序。"
        )
        return RegistrationResult(
            True,
            True,
            "已删除 MdReader 自己创建的注册项，但不会删除受保护的 UserChoice。"
            + settings_message,
        )
    return RegistrationResult(True, False, "已删除 MdReader 自己创建的文件关联，其他程序关联保持不变。")
