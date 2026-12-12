from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Optional

from mdreader.models import APP_NAME, MAX_SETTINGS_BYTES, AppSettings


class SettingsStore:
    def __init__(self, directory: Optional[Path] = None) -> None:
        if directory is None:
            app_data = os.environ.get("APPDATA")
            base = Path(app_data) if app_data else Path.home() / "AppData" / "Roaming"
            directory = base / APP_NAME
        self._directory = Path(directory)
        self.path = self._directory / "settings.json"
        self.lock_path = self._directory / "mdreader.lock"
        self.log_dir = self._directory / "logs"
        self._bad_path = self._directory / "settings.bad.json"

    def load(self) -> AppSettings:
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            return AppSettings()

        if stat.st_size > MAX_SETTINGS_BYTES:
            return self._recover_defaults()

        try:
            raw = self.path.read_bytes()
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("settings root must be an object")
        except (UnicodeError, json.JSONDecodeError, ValueError):
            return self._recover_defaults()
        return AppSettings.from_dict(data)

    def save(self, settings: AppSettings) -> None:
        validated = AppSettings.from_dict(settings.to_dict())
        payload = (json.dumps(validated.to_dict(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if len(payload) > MAX_SETTINGS_BYTES:
            raise ValueError("配置数据超过 64 KiB")

        self._directory.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self._directory,
                prefix=".settings.",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary_path = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, self.path)
            temporary_path = None
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink()
                except FileNotFoundError:
                    pass

    def clear(self) -> AppSettings:
        for path in (self.path, self._bad_path):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        return AppSettings()

    def _recover_defaults(self) -> AppSettings:
        self._directory.mkdir(parents=True, exist_ok=True)
        os.replace(self.path, self._bad_path)
        settings = AppSettings()
        self.save(settings)
        return settings
