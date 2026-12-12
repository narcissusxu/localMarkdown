from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

APP_NAME = "MdReader"
APP_USER_MODEL_ID = "MdReader.Markdown.1"
MARKDOWN_EXTENSIONS = {".md", ".markdown", ".mdown"}
SUPPORTED_EXTENSIONS = MARKDOWN_EXTENSIONS | {".txt"}
MAX_FILE_BYTES = 20 * 1024 * 1024
LARGE_DOCUMENT_BYTES = 200 * 1024
MAX_LINE_LENGTH = 100_000
MAX_SETTINGS_BYTES = 64 * 1024


class ViewMode(str, Enum):
    READING = "reading"
    SPLIT = "split"
    EDITOR = "editor"


class ThemeMode(str, Enum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


@dataclass(frozen=True)
class DiskSignature:
    mtime_ns: int
    size: int


@dataclass
class DocumentState:
    path: Optional[Path] = None
    encoding: str = "utf-8"
    bom: bool = False
    newline: str = "\n"
    read_only: bool = False
    truncated: bool = False
    fast_mode: bool = False
    dirty: bool = False
    signature: Optional[DiskSignature] = None

    @property
    def display_name(self) -> str:
        return self.path.name if self.path else "未命名.md"

    @property
    def is_text_only(self) -> bool:
        return bool(self.path and self.path.suffix.lower() == ".txt")


@dataclass
class FileReadResult:
    text: str
    state: DocumentState
    warning: str = ""


@dataclass
class AppSettings:
    schema_version: int = 1
    theme_mode: str = ThemeMode.SYSTEM.value
    body_font: str = "Microsoft YaHei UI"
    code_font: str = "Consolas"
    font_size: int = 13
    scroll_sync: bool = True
    word_wrap: bool = True
    view_mode: str = ViewMode.READING.value
    window_geometry: str = ""
    window_maximized: bool = False
    splitter_state: str = ""
    recent_files: list[str] = field(default_factory=list)
    default_handler_registered: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "AppSettings":
        defaults = cls()
        if not isinstance(data, dict):
            return defaults
        values: dict[str, Any] = {}
        string_fields = {
            "theme_mode",
            "body_font",
            "code_font",
            "view_mode",
            "window_geometry",
            "splitter_state",
        }
        bool_fields = {"scroll_sync", "word_wrap", "window_maximized", "default_handler_registered"}
        for key in string_fields:
            value = data.get(key)
            if isinstance(value, str):
                values[key] = value
        for key in bool_fields:
            value = data.get(key)
            if isinstance(value, bool):
                values[key] = value
        size = data.get("font_size")
        if isinstance(size, int) and not isinstance(size, bool) and 10 <= size <= 28:
            values["font_size"] = size
        schema = data.get("schema_version")
        if isinstance(schema, int) and not isinstance(schema, bool) and schema > 0:
            values["schema_version"] = schema
        recent = data.get("recent_files")
        if isinstance(recent, list):
            values["recent_files"] = [item for item in recent if isinstance(item, str)][:10]
        settings = cls(**{**defaults.to_dict(), **values})
        if settings.theme_mode not in {mode.value for mode in ThemeMode}:
            settings.theme_mode = ThemeMode.SYSTEM.value
        if settings.view_mode not in {mode.value for mode in ViewMode}:
            settings.view_mode = ViewMode.READING.value
        if not settings.body_font.strip():
            settings.body_font = defaults.body_font
        if not settings.code_font.strip():
            settings.code_font = defaults.code_font
        return settings
