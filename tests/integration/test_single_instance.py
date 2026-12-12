from __future__ import annotations

import socket
from uuid import uuid4

from mdreader.single_instance import MAX_MESSAGE_BYTES, MAX_PATHS, SingleInstance


def make_pair(lock_path):
    name = f"MdReader.Test.{uuid4().hex}"
    return (
        SingleInstance(name=name, lock_path=lock_path),
        SingleInstance(name=name, lock_path=lock_path),
    )


def test_second_instance_forwards_unicode_paths(qtbot, tmp_path) -> None:
    primary, secondary = make_pair(tmp_path / "instance.lock")
    received: list[list[str]] = []
    primary.pathsReceived.connect(received.append)
    assert primary.acquire()
    try:
        assert not secondary.acquire()
        paths = [
            r"C:\Users\测试 用户\Documents\第 一个 文件.md",
            r"D:\资料\with spaces\说明.markdown",
        ]
        assert secondary.send_to_primary(paths)
        qtbot.waitUntil(lambda: len(received) == len(paths), timeout=5000)
        assert received == [[path] for path in paths]
    finally:
        secondary.close()
        primary.close()


def test_second_instance_without_paths_requests_activation(qtbot, tmp_path) -> None:
    primary, secondary = make_pair(tmp_path / "instance.lock")
    received: list[list[str]] = []
    activated: list[bool] = []
    primary.pathsReceived.connect(received.append)
    primary.activateRequested.connect(lambda: activated.append(True))
    assert primary.acquire()
    try:
        assert not secondary.acquire()
        assert secondary.send_to_primary([])
        qtbot.waitUntil(lambda: bool(activated), timeout=5000)
        assert activated == [True]
        assert received == []
    finally:
        secondary.close()
        primary.close()


def test_sender_enforces_message_limits(qtbot, tmp_path) -> None:
    primary, secondary = make_pair(tmp_path / "instance.lock")
    received: list[list[str]] = []
    activated: list[bool] = []
    primary.pathsReceived.connect(received.append)
    primary.activateRequested.connect(lambda: activated.append(True))
    assert primary.acquire()
    try:
        assert not secondary.send_to_primary(["file.md"] * (MAX_PATHS + 1))
        assert not secondary.send_to_primary(["中" * MAX_MESSAGE_BYTES])
        qtbot.wait(50)
        assert received == []
        assert activated == []
    finally:
        secondary.close()
        primary.close()


def test_stale_lock_is_recovered(qtbot, tmp_path) -> None:
    lock_path = tmp_path / "instance.lock"
    lock_path.write_text(
        f"99999999\nstale\n{socket.gethostname()}\n", encoding="utf-8"
    )
    instance = SingleInstance(name=f"MdReader.Test.{uuid4().hex}", lock_path=lock_path)
    try:
        assert instance.acquire()
    finally:
        instance.close()


def test_close_releases_lock_and_allows_reacquire(qtbot, tmp_path) -> None:
    primary, secondary = make_pair(tmp_path / "instance.lock")
    assert primary.acquire()
    assert not secondary.acquire()
    primary.close()
    qtbot.wait(50)
    try:
        assert secondary.acquire()
        assert secondary.acquire()
    finally:
        secondary.close()
