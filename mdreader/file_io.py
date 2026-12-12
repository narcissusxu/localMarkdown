from __future__ import annotations

import codecs
import os
import tempfile
from pathlib import Path
from typing import Optional

from mdreader.models import (
    MAX_FILE_BYTES,
    MAX_LINE_LENGTH,
    DiskSignature,
    DocumentState,
    FileReadResult,
)

_LARGE_FILE_WARNING = "文件过大，仅显示前 20 MB"
_UNKNOWN_ENCODING_WARNING = "无法可靠识别文件编码，已按 latin-1 只读打开"


def get_disk_signature(path: str | Path) -> Optional[DiskSignature]:
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    return DiskSignature(mtime_ns=stat.st_mtime_ns, size=stat.st_size)


def _decode(data: bytes, encoding: str, allow_incomplete_tail: bool = False) -> str:
    decoder = codecs.getincrementaldecoder(encoding)("strict")
    return decoder.decode(data, final=not allow_incomplete_tail)


def _detect_encoding(data: bytes, allow_incomplete_tail: bool) -> tuple[str, str, bool] | None:
    if allow_incomplete_tail:
        return None
    try:
        from charset_normalizer import from_bytes

        match = from_bytes(data).best()
        if match is None or not match.encoding:
            return None
        if getattr(match, "percent_chaos", 100.0) > 5.0:
            return None
        if getattr(match, "percent_coherence", 0.0) < 0.8:
            return None
        encoding = match.encoding.lower().replace("_", "-")
        return _decode(data, encoding), encoding, False
    except (ImportError, LookupError, UnicodeError, AttributeError):
        return None


def _detect_newline(text: str) -> str:
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    return "\r\n" if crlf > lf and crlf else "\n"


def _truncate_long_lines(text: str) -> tuple[str, bool]:
    lines = text.splitlines(keepends=True)
    truncated = False
    result: list[str] = []
    for line in lines:
        if line.endswith("\r\n"):
            body, ending = line[:-2], "\r\n"
        elif line.endswith(("\r", "\n")):
            body, ending = line[:-1], line[-1:]
        else:
            body, ending = line, ""
        if len(body) > MAX_LINE_LENGTH:
            body = body[:MAX_LINE_LENGTH]
            truncated = True
        result.append(body + ending)
    return "".join(result), truncated


def read_document(path: str | Path) -> FileReadResult:
    document_path = Path(path)
    initial_signature = get_disk_signature(document_path)
    oversized = initial_signature is not None and initial_signature.size > MAX_FILE_BYTES
    with document_path.open("rb") as stream:
        raw = stream.read(MAX_FILE_BYTES)

    bom = raw.startswith(codecs.BOM_UTF8)
    text: str | None = None
    encoding = "utf-8"
    unknown_encoding = False

    if bom:
        try:
            text = _decode(raw[len(codecs.BOM_UTF8) :], "utf-8", oversized)
        except UnicodeError:
            pass
    else:
        try:
            text = _decode(raw, "utf-8", oversized)
        except UnicodeError:
            pass

    if text is None:
        try:
            text = _decode(raw, "gb18030", oversized)
            encoding = "gb18030"
            bom = False
        except UnicodeError:
            detected = _detect_encoding(raw, oversized)
            if detected is not None:
                text, encoding, bom = detected
            else:
                text = raw.decode("latin-1")
                encoding = "latin-1"
                bom = False
                unknown_encoding = True

    newline = _detect_newline(text)
    text, lines_truncated = _truncate_long_lines(text)
    truncated = oversized or lines_truncated
    read_only = unknown_encoding or truncated or document_path.suffix.lower() == ".txt"
    fast_mode = truncated

    if oversized:
        warning = _LARGE_FILE_WARNING
    elif lines_truncated:
        warning = f"{_UNKNOWN_ENCODING_WARNING}；已截断" if unknown_encoding else "已截断"
    elif unknown_encoding:
        warning = _UNKNOWN_ENCODING_WARNING
    else:
        warning = ""

    state = DocumentState(
        path=document_path,
        encoding=encoding,
        bom=bom,
        newline=newline,
        read_only=read_only,
        truncated=truncated,
        fast_mode=fast_mode,
        signature=get_disk_signature(document_path) or initial_signature,
    )
    return FileReadResult(text=text, state=state, warning=warning)


def save_document(
    path: str | Path,
    text: str,
    *,
    encoding: str = "utf-8",
    bom: bool = False,
    newline: str = "\n",
) -> DiskSignature:
    if newline not in {"\n", "\r\n"}:
        raise ValueError("newline 必须是 '\\n' 或 '\\r\\n'")

    normalized_encoding = codecs.lookup(encoding).name
    if normalized_encoding == "utf-8-sig":
        normalized_encoding = "utf-8"
    if bom and normalized_encoding != "utf-8":
        raise ValueError("BOM 仅支持 UTF-8 编码")

    normalized_text = text.replace("\r\n", "\n").replace("\r", "\n")
    if newline == "\r\n":
        normalized_text = normalized_text.replace("\n", "\r\n")
    payload = normalized_text.encode(normalized_encoding)
    if bom:
        payload = codecs.BOM_UTF8 + payload

    document_path = Path(path)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=document_path.parent,
            prefix=f".{document_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, document_path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass

    signature = get_disk_signature(document_path)
    if signature is None:
        raise OSError(f"无法读取保存后的文件状态：{document_path}")
    return signature
