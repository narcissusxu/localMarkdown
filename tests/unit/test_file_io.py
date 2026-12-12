from __future__ import annotations

import codecs

import pytest

import mdreader.file_io as file_io
from mdreader.file_io import get_disk_signature, read_document, save_document
from mdreader.models import MAX_FILE_BYTES, MAX_LINE_LENGTH, DiskSignature


def test_disk_signature_and_missing_file(tmp_path):
    path = tmp_path / "文档.md"
    assert get_disk_signature(path) is None
    path.write_bytes("中文".encode("utf-8"))
    signature = get_disk_signature(path)
    assert signature is not None
    assert signature.size == len("中文".encode("utf-8"))
    assert get_disk_signature(path) == signature


def test_read_utf8_chinese_emoji_crlf_and_space_path(tmp_path):
    path = tmp_path / "中文 空格 😀.md"
    text = "# 标题\r\n\r\nEmoji 😀\r\n"
    path.write_bytes(text.encode("utf-8"))

    result = read_document(path)

    assert result.text == text
    assert result.state.path == path
    assert result.state.encoding == "utf-8"
    assert not result.state.bom
    assert result.state.newline == "\r\n"
    assert not result.state.read_only
    assert result.state.signature == get_disk_signature(path)
    assert result.warning == ""


def test_read_utf8_bom_and_lf(tmp_path):
    path = tmp_path / "bom.markdown"
    path.write_bytes(codecs.BOM_UTF8 + "中文\n😀\n".encode("utf-8"))

    result = read_document(path)

    assert result.text == "中文\n😀\n"
    assert result.state.encoding == "utf-8"
    assert result.state.bom
    assert result.state.newline == "\n"
    assert not result.state.read_only


def test_read_gb18030(tmp_path):
    path = tmp_path / "中文.md"
    text = "第一行\r\n第二行：中文\r\n"
    path.write_bytes(text.encode("gb18030"))

    result = read_document(path)

    assert result.text == text
    assert result.state.encoding == "gb18030"
    assert not result.state.bom
    assert result.state.newline == "\r\n"
    assert not result.state.read_only


def test_read_latin1_fallback_is_read_only(tmp_path):
    path = tmp_path / "legacy.md"
    path.write_bytes(b"caf\xe9\xff\r\n")

    result = read_document(path)

    assert result.text == "caféÿ\r\n"
    assert result.state.encoding == "latin-1"
    assert result.state.read_only
    assert not result.state.fast_mode
    assert "latin-1" in result.warning
    assert "只读" in result.warning


def test_txt_is_always_read_only(tmp_path):
    path = tmp_path / "notes.TXT"
    path.write_bytes(b"plain text")

    result = read_document(path)

    assert result.text == "plain text"
    assert result.state.read_only
    assert not result.state.truncated


def test_save_normalizes_newlines_and_writes_utf8_bom(tmp_path):
    path = tmp_path / "保存 中文 😀.md"
    signature = save_document(
        path,
        "一\r\n二\r三\n四",
        encoding="utf-8",
        bom=True,
        newline="\r\n",
    )

    expected = codecs.BOM_UTF8 + "一\r\n二\r\n三\r\n四".encode("utf-8")
    assert path.read_bytes() == expected
    assert signature == get_disk_signature(path)
    assert signature.size == len(expected)
    result = read_document(path)
    assert result.state.bom
    assert result.state.newline == "\r\n"
    assert result.text == "一\r\n二\r\n三\r\n四"


def test_save_gb18030_with_lf(tmp_path):
    path = tmp_path / "gb.md"
    save_document(path, "中文\r\n测试", encoding="gb18030", newline="\n")

    assert path.read_bytes() == "中文\n测试".encode("gb18030")


def test_atomic_save_failure_preserves_original_and_cleans_temp(tmp_path, monkeypatch):
    path = tmp_path / "atomic.md"
    original = "原内容\r\n".encode("utf-8")
    path.write_bytes(original)

    def fail_replace(source, target):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(file_io.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        save_document(path, "不应覆盖")

    assert path.read_bytes() == original
    assert list(tmp_path.glob("*.tmp")) == []


def test_exact_20_mib_is_not_file_size_truncated(tmp_path):
    path = tmp_path / "exact.md"
    line = b"a" * 999 + b"\n"
    data = line * (MAX_FILE_BYTES // len(line)) + b"a" * (MAX_FILE_BYTES % len(line))
    assert len(data) == MAX_FILE_BYTES
    path.write_bytes(data)

    result = read_document(path)

    assert len(result.text) == MAX_FILE_BYTES
    assert not result.state.truncated
    assert not result.state.fast_mode
    assert not result.state.read_only
    assert result.warning == ""


def test_over_20_mib_drops_incomplete_utf8_character(tmp_path):
    path = tmp_path / "large.md"
    line = b"a" * 999 + b"\n"
    prefix_length = MAX_FILE_BYTES - 2
    prefix = line * (prefix_length // len(line)) + b"a" * (prefix_length % len(line))
    assert len(prefix) == prefix_length
    path.write_bytes(prefix + "😀".encode("utf-8") + b"ignored")

    result = read_document(path)

    assert result.text == prefix.decode("utf-8")
    assert result.state.truncated
    assert result.state.fast_mode
    assert result.state.read_only
    assert result.warning == "文件过大，仅显示前 20 MB"


def test_long_line_is_display_truncated_and_read_only(tmp_path):
    path = tmp_path / "long-line.md"
    path.write_text("a" * (MAX_LINE_LENGTH + 25) + "\n保留", encoding="utf-8", newline="")

    result = read_document(path)

    assert result.text == "a" * MAX_LINE_LENGTH + "\n保留"
    assert result.state.truncated
    assert result.state.fast_mode
    assert result.state.read_only
    assert result.warning == "已截断"


def test_save_returns_new_disk_signature(tmp_path):
    path = tmp_path / "signature.md"
    path.write_bytes(b"old")
    before = get_disk_signature(path)

    after = save_document(path, "new contents")

    assert isinstance(after, DiskSignature)
    assert after == get_disk_signature(path)
    assert after.size == len(b"new contents")
    assert after != before
