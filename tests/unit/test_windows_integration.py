from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

import mdreader.windows_integration as integration


class FakeRegistry:
    def __init__(self) -> None:
        self.data: dict[str, dict[str, tuple[object, int]]] = {}
        self.writes: list[tuple[str, str]] = []
        self.deletes: list[tuple[str, str | None]] = []
        self.notifications = 0

    @staticmethod
    def _path(path: str) -> str:
        return path.strip("\\")

    @staticmethod
    def _protected(path: str) -> bool:
        return any(part.casefold() == "userchoice" for part in path.split("\\"))

    def seed(self, path: str, name: str, value: object, value_type: int = 1) -> None:
        normalized = self._path(path)
        parts = normalized.split("\\")
        for index in range(1, len(parts) + 1):
            self.data.setdefault("\\".join(parts[:index]), {})
        self.data[normalized][name] = (value, value_type)

    def value(self, path: str, name: str = "") -> object:
        return self.data[self._path(path)][name][0]

    def has_value(self, path: str, name: str) -> bool:
        return name in self.data.get(self._path(path), {})

    def has_key(self, path: str) -> bool:
        return self._path(path) in self.data

    def OpenKey(self, _root: int, path: str, _reserved: int = 0, access: int = 0):  # noqa: N802
        del access
        normalized = self._path(path)
        if normalized not in self.data:
            raise FileNotFoundError(path)
        return FakeKey(self, normalized)

    def CreateKey(self, _root: int, path: str):  # noqa: N802
        normalized = self._path(path)
        if self._protected(normalized):
            raise AssertionError("不得创建 UserChoice")
        parts = normalized.split("\\")
        for index in range(1, len(parts) + 1):
            self.data.setdefault("\\".join(parts[:index]), {})
        return FakeKey(self, normalized)

    def SetValueEx(self, key: "FakeKey", name: str, _reserved: int, value_type: int, value: object) -> None:  # noqa: N802
        if self._protected(key.path):
            raise AssertionError("不得写入 UserChoice")
        self.data.setdefault(key.path, {})[name] = (value, value_type)
        self.writes.append((key.path, name))

    def QueryValueEx(self, key: "FakeKey", name: str):  # noqa: N802
        try:
            return self.data[key.path][name]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc

    def DeleteValue(self, key: "FakeKey", name: str) -> None:  # noqa: N802
        if self._protected(key.path):
            raise AssertionError("不得删除 UserChoice 值")
        try:
            del self.data[key.path][name]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc
        self.deletes.append((key.path, name))

    def QueryInfoKey(self, key: "FakeKey"):  # noqa: N802
        prefix = key.path + "\\"
        children = {
            path[len(prefix) :].split("\\", 1)[0]
            for path in self.data
            if path.startswith(prefix)
        }
        return len(children), len(self.data[key.path]), 0

    def EnumKey(self, key: "FakeKey", index: int) -> str:  # noqa: N802
        prefix = key.path + "\\"
        children = sorted(
            {
                path[len(prefix) :].split("\\", 1)[0]
                for path in self.data
                if path.startswith(prefix)
            }
        )
        return children[index]

    def DeleteKey(self, _root: int, path: str) -> None:  # noqa: N802
        normalized = self._path(path)
        if self._protected(normalized):
            raise AssertionError("不得删除 UserChoice")
        if normalized not in self.data:
            raise FileNotFoundError(path)
        prefix = normalized + "\\"
        if any(candidate.startswith(prefix) for candidate in self.data):
            raise OSError(f"键仍有子项：{path}")
        del self.data[normalized]
        self.deletes.append((normalized, None))

    def notify(self) -> None:
        self.notifications += 1


class FakeKey:
    def __init__(self, registry: FakeRegistry, path: str) -> None:
        self.registry = registry
        self.path = path

    def __enter__(self) -> "FakeKey":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


@pytest.fixture
def fake_registry(monkeypatch: pytest.MonkeyPatch) -> FakeRegistry:
    registry = FakeRegistry()
    for name in (
        "OpenKey",
        "CreateKey",
        "SetValueEx",
        "QueryValueEx",
        "DeleteValue",
        "QueryInfoKey",
        "EnumKey",
        "DeleteKey",
    ):
        monkeypatch.setattr(integration.winreg, name, getattr(registry, name))
    monkeypatch.setattr(integration, "_notify_association_changed", registry.notify)
    monkeypatch.setattr(integration.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        integration.sys, "executable", r"D:\Applications\MdReader\MdReader.exe"
    )
    return registry


def test_open_command_and_executable_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    executable = r"C:\Program Files\Md Reader\MdReader.exe"
    assert integration.quote_open_command(executable) == (
        '"C:\\Program Files\\Md Reader\\MdReader.exe" "%1"'
    )
    assert integration.resolve_executable(executable) == executable
    with pytest.raises(ValueError, match="绝对路径"):
        integration.resolve_executable(r"MdReader\MdReader.exe")
    with pytest.raises(ValueError, match="临时"):
        integration.resolve_executable(
            str(Path(tempfile.gettempdir()) / "_MEI123" / "MdReader.exe")
        )

    monkeypatch.delattr(integration.sys, "frozen", raising=False)
    with pytest.raises(RuntimeError, match="开发环境"):
        integration.resolve_executable()


def test_system_theme_and_user_choice_take_precedence(fake_registry: FakeRegistry) -> None:
    fake_registry.seed(integration.THEME_KEY, "AppsUseLightTheme", 0, 4)
    assert not integration.system_uses_light_theme()
    fake_registry.seed(integration.THEME_KEY, "AppsUseLightTheme", 1, 4)
    assert integration.system_uses_light_theme()

    fake_registry.seed(integration.MD_KEY, "", integration.PROG_ID)
    fake_registry.seed(integration.USER_CHOICE_KEY, "ProgId", "Other.markdown")
    assert not integration.is_default_handler()
    fake_registry.seed(integration.USER_CHOICE_KEY, "ProgId", integration.PROG_ID)
    assert integration.is_default_handler()


def test_register_fresh_association_plan(fake_registry: FakeRegistry) -> None:
    result = integration.register_default_handler()

    assert result.success and not result.needs_user_action
    executable = r"D:\Applications\MdReader\MdReader.exe"
    assert fake_registry.value(integration.MD_KEY) == integration.PROG_ID
    for extension in (".md", ".markdown", ".mdown"):
        key = rf"{integration.CLASSES_ROOT}\{extension}\OpenWithProgids"
        assert fake_registry.value(key, integration.PROG_ID) == b""
        if extension != ".md":
            assert not fake_registry.has_value(rf"{integration.CLASSES_ROOT}\{extension}", "")
    assert fake_registry.value(
        rf"{integration.PROG_ID_KEY}\shell\open\command"
    ) == f'"{executable}" "%1"'
    assert fake_registry.value(
        rf"{integration.PROG_ID_KEY}\DefaultIcon"
    ) == f'"{executable}",0'
    assert fake_registry.value(rf"{integration.PROG_ID_KEY}\shell\open", "FriendlyAppName") == "MdReader"
    assert fake_registry.value(
        rf"{integration.PROG_ID_KEY}\Application", "AppUserModelID"
    ) == "MdReader.Markdown.1"
    assert fake_registry.notifications == 1


def test_register_preserves_foreign_default_and_opens_settings(
    fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_registry.seed(integration.MD_KEY, "", "Other.markdown")
    fake_registry.seed(integration.USER_CHOICE_KEY, "ProgId", "Other.markdown")
    opened: list[bool] = []
    monkeypatch.setattr(
        integration, "open_default_apps_settings", lambda: opened.append(True) or True
    )

    result = integration.register_default_handler()

    assert result.success and result.needs_user_action
    assert opened == [True]
    assert ".md → MdReader" in result.message
    assert fake_registry.value(integration.MD_KEY) == integration.PROG_ID
    assert fake_registry.value(integration.USER_CHOICE_KEY, "ProgId") == "Other.markdown"
    assert not any(integration.USER_CHOICE_KEY in path for path, _ in fake_registry.writes)


def test_register_in_development_does_not_touch_registry(
    fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(integration.sys, "frozen", raising=False)

    result = integration.register_default_handler()

    assert not result.success and not result.needs_user_action
    assert "开发环境" in result.message
    assert fake_registry.writes == []


def test_unregister_deletes_only_mdreader_entries_and_preserves_foreign_default(
    fake_registry: FakeRegistry,
) -> None:
    fake_registry.seed(integration.MD_KEY, "", "Other.markdown")
    fake_registry.seed(integration.MD_KEY, "Other.markdown", "")
    fake_registry.seed(integration.USER_CHOICE_KEY, "ProgId", "Other.markdown")
    for key in integration.MARKDOWN_EXTENSION_KEYS.values():
        fake_registry.seed(rf"{key}\OpenWithProgids", integration.PROG_ID, b"")
    fake_registry.seed(rf"{integration.PROG_ID_KEY}\DefaultIcon", "", "icon")
    fake_registry.seed(rf"{integration.PROG_ID_KEY}\shell\open\command", "", "command")
    fake_registry.seed(integration.PROG_ID_KEY, "", "document")

    result = integration.unregister_default_handler()

    assert result.success and not result.needs_user_action
    assert fake_registry.value(integration.MD_KEY) == "Other.markdown"
    assert fake_registry.value(integration.MD_KEY, "Other.markdown") == ""
    assert not fake_registry.has_value(rf"{integration.MD_KEY}\OpenWithProgids", integration.PROG_ID)
    assert not fake_registry.has_key(integration.PROG_ID_KEY)
    assert fake_registry.value(integration.USER_CHOICE_KEY, "ProgId") == "Other.markdown"
    assert not any(integration.USER_CHOICE_KEY in path for path, _ in fake_registry.deletes)


def test_unregister_clears_only_owned_legacy_default_and_never_user_choice(
    fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_registry.seed(integration.MD_KEY, "", integration.PROG_ID)
    fake_registry.seed(rf"{integration.MD_KEY}\OpenWithProgids", integration.PROG_ID, b"")
    fake_registry.seed(integration.USER_CHOICE_KEY, "ProgId", integration.PROG_ID)
    fake_registry.seed(integration.USER_CHOICE_KEY, "Hash", "protected")
    fake_registry.seed(integration.PROG_ID_KEY, "", "document")
    monkeypatch.setattr(integration, "open_default_apps_settings", lambda: True)

    result = integration.unregister_default_handler()

    assert result.success and result.needs_user_action
    assert not fake_registry.has_value(integration.MD_KEY, "")
    assert fake_registry.value(integration.USER_CHOICE_KEY, "Hash") == "protected"
    assert not any(integration.USER_CHOICE_KEY in path for path, _ in fake_registry.deletes)


def test_registry_error_contains_key_and_reason(
    fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    def deny_write(*_args: object) -> None:
        raise PermissionError("模拟拒绝访问")

    monkeypatch.setattr(integration.winreg, "SetValueEx", deny_write)
    result = integration.register_default_handler()

    assert not result.success
    assert integration.MD_KEY in result.message
    assert "模拟拒绝访问" in result.message
