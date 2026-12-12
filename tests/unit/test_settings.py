from __future__ import annotations

import json
from pathlib import Path

import pytest

import mdreader.settings as settings_module
from mdreader.models import MAX_SETTINGS_BYTES, AppSettings, ThemeMode, ViewMode
from mdreader.settings import SettingsStore


def test_explicit_directory_paths(tmp_path):
    directory = tmp_path / "指定 配置"
    store = SettingsStore(directory)

    assert store.path == directory / "settings.json"
    assert store.lock_path == directory / "mdreader.lock"
    assert store.log_dir == directory / "logs"
    assert store.load() == AppSettings()
    assert not directory.exists()


def test_default_directory_uses_appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))

    store = SettingsStore()

    assert store.path == tmp_path / "Roaming" / "MdReader" / "settings.json"


def test_default_directory_without_appdata(tmp_path, monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))

    store = SettingsStore()

    assert store.path == tmp_path / "home" / "AppData" / "Roaming" / "MdReader" / "settings.json"


def test_save_load_round_trip_and_recent_limit(tmp_path):
    store = SettingsStore(tmp_path / "config")
    recent = [f"C:/目录/file {index}.md" for index in range(14)]
    settings = AppSettings(
        theme_mode=ThemeMode.DARK.value,
        view_mode=ViewMode.EDITOR.value,
        body_font="中文字体",
        font_size=18,
        scroll_sync=False,
        recent_files=recent,
    )

    store.save(settings)
    loaded = store.load()

    assert loaded.theme_mode == ThemeMode.DARK.value
    assert loaded.view_mode == ViewMode.EDITOR.value
    assert loaded.body_font == "中文字体"
    assert loaded.font_size == 18
    assert not loaded.scroll_sync
    assert loaded.recent_files == recent[:10]
    assert len(loaded.recent_files) == 10
    assert "中文字体" in store.path.read_text(encoding="utf-8")
    assert list(store.path.parent.glob("*.tmp")) == []


def test_field_validation_uses_defaults_without_corruption_backup(tmp_path):
    store = SettingsStore(tmp_path)
    store.path.write_text(
        json.dumps(
            {
                "theme_mode": "invalid",
                "view_mode": "invalid",
                "body_font": "  ",
                "code_font": 123,
                "font_size": 99,
                "scroll_sync": "yes",
                "word_wrap": False,
                "recent_files": ["one.md", 2, "three.md"],
            }
        ),
        encoding="utf-8",
    )

    loaded = store.load()
    defaults = AppSettings()

    assert loaded.theme_mode == defaults.theme_mode
    assert loaded.view_mode == defaults.view_mode
    assert loaded.body_font == defaults.body_font
    assert loaded.code_font == defaults.code_font
    assert loaded.font_size == defaults.font_size
    assert loaded.scroll_sync == defaults.scroll_sync
    assert not loaded.word_wrap
    assert loaded.recent_files == ["one.md", "three.md"]
    assert not (tmp_path / "settings.bad.json").exists()


@pytest.mark.parametrize(
    "content",
    [
        b"{not valid json",
        b"[]",
        b'"a string"',
        b"\xff\xfe\x00",
    ],
)
def test_damaged_or_non_dict_settings_are_backed_up_and_rebuilt(tmp_path, content):
    store = SettingsStore(tmp_path)
    store.path.write_bytes(content)

    loaded = store.load()

    assert loaded == AppSettings()
    assert (tmp_path / "settings.bad.json").read_bytes() == content
    assert json.loads(store.path.read_text(encoding="utf-8")) == AppSettings().to_dict()


def test_oversized_settings_are_backed_up_before_rebuild(tmp_path):
    store = SettingsStore(tmp_path)
    content = b"{}" + b" " * MAX_SETTINGS_BYTES
    assert len(content) > MAX_SETTINGS_BYTES
    store.path.write_bytes(content)

    loaded = store.load()

    assert loaded == AppSettings()
    assert (tmp_path / "settings.bad.json").read_bytes() == content
    assert store.path.stat().st_size <= MAX_SETTINGS_BYTES


def test_exact_64_kib_valid_settings_are_not_backed_up(tmp_path):
    store = SettingsStore(tmp_path)
    content = b"{}" + b" " * (MAX_SETTINGS_BYTES - 2)
    assert len(content) == MAX_SETTINGS_BYTES
    store.path.write_bytes(content)

    assert store.load() == AppSettings()
    assert store.path.read_bytes() == content
    assert not (tmp_path / "settings.bad.json").exists()


def test_atomic_save_failure_preserves_existing_settings(tmp_path, monkeypatch):
    store = SettingsStore(tmp_path)
    store.save(AppSettings(theme_mode=ThemeMode.LIGHT.value))
    original = store.path.read_bytes()

    def fail_replace(source, target):
        raise OSError("simulated settings replace failure")

    monkeypatch.setattr(settings_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated settings replace failure"):
        store.save(AppSettings(theme_mode=ThemeMode.DARK.value))

    assert store.path.read_bytes() == original
    assert store.load().theme_mode == ThemeMode.LIGHT.value
    assert list(tmp_path.glob("*.tmp")) == []


def test_clear_only_removes_configuration(tmp_path):
    store = SettingsStore(tmp_path)
    store.save(AppSettings(recent_files=["secret.md"], default_handler_registered=True))
    store._bad_path.write_bytes(b"old bad settings")
    store.lock_path.write_bytes(b"lock")
    store.log_dir.mkdir()
    log_path = store.log_dir / "mdreader.log"
    log_path.write_text("log", encoding="utf-8")

    cleared = store.clear()

    assert cleared == AppSettings()
    assert cleared.recent_files == []
    assert not store.path.exists()
    assert not store._bad_path.exists()
    assert store.lock_path.read_bytes() == b"lock"
    assert log_path.read_text(encoding="utf-8") == "log"
    assert store.load() == AppSettings()
