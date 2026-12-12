from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence, cast
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml, unescapeAll
from markdown_it.renderer import RendererHTML
from markdown_it.rules_block import StateBlock
from markdown_it.rules_core import StateCore
from markdown_it.token import Token
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from pygments import lex
from pygments.lexers import get_lexer_by_name
from pygments.token import Token as PygmentsToken
from pygments.util import ClassNotFound

_CHUNK_SOURCE_BYTES = 16 * 1024
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_ALLOWED_TAGS = {
    "a", "blockquote", "br", "code", "div", "em", "h1", "h2", "h3",
    "h4", "h5", "h6", "hr", "img", "li", "ol", "p", "pre", "s",
    "span", "strong", "sup", "table", "tbody", "td", "th", "thead", "tr", "ul",
}
_TOKEN_COLORS = (
    (PygmentsToken.Comment, ("#008000", "#6a9955")),
    (PygmentsToken.Keyword, ("#0000cc", "#569cd6")),
    (PygmentsToken.Literal.String, ("#a31515", "#ce9178")),
    (PygmentsToken.Literal.Number, ("#098658", "#b5cea8")),
    (PygmentsToken.Name.Function, ("#795e26", "#dcdcaa")),
    (PygmentsToken.Name.Class, ("#267f99", "#4ec9b0")),
    (PygmentsToken.Name.Builtin, ("#008080", "#4ec9b0")),
    (PygmentsToken.Error, ("#cd3131", "#f44747")),
)


@dataclass
class RenderedChunk:
    start_line: int
    end_line: int
    source_hash: str
    html: str
    code_blocks: dict[str, str]


class _QtRenderer(RendererHTML):
    def __init__(self, parser: Any = None) -> None:
        super().__init__(parser)
        self.dark = False
        self.base_dir = Path.cwd()
        self._link_stack: list[bool] = []
        # 本次 render 产出的代码块：anchor_id -> 原始源码
        self.code_blocks: dict[str, str] = {}

    def render(
        self, tokens: Sequence[Token], options: Any, env: Any
    ) -> str:
        self._link_stack = []
        self.code_blocks = {}
        return super().render(tokens, options, env)

    def renderToken(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        token = tokens[idx]
        if token.tag not in _ALLOWED_TAGS:
            return escapeHtml(token.content) if token.nesting == 0 else ""
        return super().renderToken(tokens, idx, options, env)

    @staticmethod
    def renderAttrs(token: Token) -> str:
        result = ""
        for key, value in token.attrItems():
            if key == "class" and token.tag in {"ul", "ol", "li"}:
                result += f' class="{escapeHtml(str(value))}"'
            elif key == "start" and token.tag == "ol" and str(value).isdigit():
                result += f' start="{value}"'
            elif key == "style" and token.tag in {"th", "td"}:
                match = re.fullmatch(r"text-align:\s*(left|right|center)", str(value))
                if match:
                    result += f' align="{match.group(1)}"'
        return result

    def html_block(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        return escapeHtml(tokens[idx].content)

    def html_inline(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        content = tokens[idx].content
        if "task-list-item-checkbox" in content and 'type="checkbox"' in content:
            return "☑" if 'checked="checked"' in content else "☐"
        return escapeHtml(content)

    def code_inline(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        background = "#1e1e1e" if self.dark else "#f5f5f5"
        return (
            f'<code style="font-family:Consolas,monospace; background-color:{background}">'
            f"{escapeHtml(tokens[idx].content)}</code>"
        )

    def code_block(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        source = tokens[idx].content
        anchor = self._register_code(source)
        return self._code_container("", escapeHtml(source), anchor)

    def fence(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        token = tokens[idx]
        info = unescapeAll(token.info).strip() if token.info else ""
        language = info.split(maxsplit=1)[0] if info else ""
        source = token.content
        anchor = self._register_code(source)
        highlighted = ""
        if language:
            try:
                lexer = get_lexer_by_name(language, stripnl=False, ensurenl=False)
            except ClassNotFound:
                pass
            else:
                highlighted = self._highlight(source, lexer)
        return self._code_container(language, highlighted or escapeHtml(source), anchor)

    def _highlight(self, source: str, lexer: Any) -> str:
        result: list[str] = []
        for token_type, value in lex(source, lexer):
            color = ""
            for category, colors in _TOKEN_COLORS:
                if token_type in category:
                    color = colors[1 if self.dark else 0]
                    break
            escaped = escapeHtml(value)
            if color:
                result.append(f'<span style="color:{color}">{escaped}</span>')
            else:
                result.append(escaped)
        return "".join(result)

    def _register_code(self, source: str) -> str:
        """为代码块分配稳定锚点 id（基于原始源码哈希），并登记原始内容。"""
        anchor = "cb-" + hashlib.sha256(source.encode("utf-8")).hexdigest()[:10]
        self.code_blocks[anchor] = source
        return anchor

    def _code_container(self, language: str, content: str, anchor: str) -> str:
        background = "#1e1e1e" if self.dark else "#f5f5f5"
        label = ""
        class_attr = ""
        if language:
            escaped_language = escapeHtml(language)
            label = f'<div class="code-language">{escaped_language}</div>\n'
            class_attr = f' class="language-{escaped_language}"'
        return (
            f'{label}<pre style="background-color:{background}; font-family:Consolas,monospace">'
            f'<a name="{anchor}"></a>'
            f'<code{class_attr} style="font-family:Consolas,monospace">{content}</code></pre>\n'
        )

    def link_open(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        token = tokens[idx]
        href = str(token.attrGet("href") or "")
        safe = self._safe_href(href)
        self._link_stack.append(safe)
        if not safe:
            return ""
        title = token.attrGet("title")
        title_attr = f' title="{escapeHtml(str(title))}"' if title is not None else ""
        return f'<a href="{escapeHtml(href)}"{title_attr}>'

    def link_close(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        return "</a>" if self._link_stack and self._link_stack.pop() else ""

    @staticmethod
    def _safe_href(href: str) -> bool:
        candidate = html.unescape(href).strip()
        if not candidate or any(ord(char) < 0x20 or ord(char) == 0x7F for char in candidate):
            return False
        if candidate.startswith("#"):
            return True
        try:
            parsed = urlsplit(candidate)
        except ValueError:
            return False
        if parsed.scheme:
            return parsed.scheme.lower() in {"http", "https", "mailto"}
        return not parsed.netloc

    def image(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        token = tokens[idx]
        src = str(token.attrGet("src") or "")
        path = self._local_image_path(src)
        if path is None:
            return self._image_placeholder(src)
        try:
            if not path.is_file():
                return self._image_placeholder(src)
            file_url = path.as_uri()
        except (OSError, ValueError):
            return self._image_placeholder(src)
        alt = self.renderInlineAsText(token.children, options, env)
        title = token.attrGet("title")
        title_attr = f' title="{escapeHtml(str(title))}"' if title is not None else ""
        return (
            f'<img src="{escapeHtml(file_url)}" alt="{escapeHtml(alt)}"{title_attr}>'
        )

    def _local_image_path(self, src: str) -> Path | None:
        candidate = html.unescape(src).strip()
        if not candidate or any(ord(char) < 0x20 or ord(char) == 0x7F for char in candidate):
            return None
        try:
            if candidate.lower().startswith("file:"):
                parsed = urlsplit(candidate)
                path_text = unquote(parsed.path)
                if parsed.netloc and parsed.netloc.lower() != "localhost":
                    path_text = f"//{parsed.netloc}{path_text}"
                elif re.match(r"^/[A-Za-z]:", path_text):
                    path_text = path_text[1:]
            elif _WINDOWS_DRIVE.match(candidate):
                path_text = unquote(candidate)
            else:
                parsed = urlsplit(candidate)
                if parsed.scheme or parsed.netloc:
                    return None
                path_text = unquote(parsed.path)
            path = Path(path_text)
            if not path.is_absolute():
                path = self.base_dir / path
            return path.resolve()
        except (OSError, ValueError):
            return None

    @staticmethod
    def _image_placeholder(src: str) -> str:
        display_path = unquote(html.unescape(src), errors="replace")
        return f'<span class="image-placeholder">□ {escapeHtml(display_path)}</span>'

    def footnote_block_open(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        return '<hr class="footnotes-sep">\n<div class="footnotes">\n<ol class="footnotes-list">\n'

    def footnote_block_close(self, tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        return "</ol>\n</div>\n"


class MarkdownRenderer:
    def __init__(self, dark: bool = False) -> None:
        self._md = MarkdownIt(
            "commonmark",
            {"html": False, "linkify": False, "typographer": False},
            renderer_cls=_QtRenderer,
        ).enable(["table", "strikethrough"])
        self._md.use(tasklists_plugin).use(footnote_plugin)
        self._renderer = cast(_QtRenderer, self._md.renderer)
        self._renderer.rules["footnote_block_open"] = self._renderer.footnote_block_open
        self._renderer.rules["footnote_block_close"] = self._renderer.footnote_block_close
        self.set_dark(dark)

    def set_dark(self, dark: bool) -> None:
        self._renderer.dark = bool(dark)

    @property
    def code_blocks(self) -> dict[str, str]:
        """最近一次 render(...) 收集到的代码块：anchor_id -> 原始源码。"""
        return self._renderer.code_blocks

    def render(self, text: str, base_dir: Optional[Path] = None) -> str:
        self._set_base_dir(base_dir)
        env: dict[str, Any] = {}
        return self._renderer.render(self._md.parse(text, env), self._md.options, env)

    def render_chunks(
        self, text: str, base_dir: Optional[Path] = None
    ) -> list[RenderedChunk]:
        return list(self.iter_render_chunks(text, base_dir))

    def iter_render_chunks(
        self, text: str, base_dir: Optional[Path] = None
    ) -> Iterator[RenderedChunk]:
        """Render one source chunk at a time so callers can yield to Qt."""
        self._set_base_dir(base_dir)
        normalized = _normalize_source(text)
        if _needs_global_parse(normalized):
            yield from self._render_chunks_whole(normalized)
            return

        lines = _source_lines(normalized)
        env: dict[str, Any] = {}
        current: list[Token] = []
        chunk_start = 0
        chunk_end = 0
        previous_map_end = 0
        for unit in _iter_block_units(self._md, normalized, env):
            mapped = [token.map for token in unit if token.map is not None]
            if not mapped:
                start = end = previous_map_end
            else:
                start = mapped[0][0]
                end = max(item[1] for item in mapped)
            previous_map_end = max(previous_map_end, end)
            candidate_end = max(chunk_end, end)
            candidate_size = _source_size(lines, chunk_start, candidate_end)
            if current and candidate_size > _CHUNK_SOURCE_BYTES:
                yield self._render_chunk(lines, chunk_start, chunk_end, current, env)
                chunk_start = chunk_end
                current = []
                candidate_end = end
            current.extend(unit)
            chunk_end = max(chunk_start, candidate_end)
        if current:
            yield self._render_chunk(lines, chunk_start, len(lines), current, env)

    def _render_chunks_whole(self, text: str) -> Iterator[RenderedChunk]:
        """Keep cross-chunk references and footnotes on markdown-it's global path."""
        lines = _source_lines(text)
        env: dict[str, Any] = {}
        units = _top_level_units(self._md.parse(text, env))
        groups: list[tuple[int, int, list[Token]]] = []
        current: list[Token] = []
        chunk_start = 0
        chunk_end = 0
        previous_map_end = 0
        for unit in units:
            first = unit[0]
            mapped = [token.map for token in unit if token.map is not None]
            if first.type == "footnote_block_open" or not mapped:
                start = end = previous_map_end
            else:
                start = mapped[0][0]
                end = max(item[1] for item in mapped)
            previous_map_end = max(previous_map_end, end)
            candidate_end = max(chunk_end, end)
            candidate_size = _source_size(lines, chunk_start, candidate_end)
            if current and candidate_size > _CHUNK_SOURCE_BYTES:
                groups.append((chunk_start, chunk_end, current))
                chunk_start = chunk_end
                current = []
                candidate_end = end
            current.extend(unit)
            chunk_end = max(chunk_start, candidate_end)
        if current:
            groups.append((chunk_start, len(lines), current))
        for start, end, group_tokens in groups:
            yield self._render_chunk(lines, start, end, group_tokens, env, inline_done=True)

    def _render_chunk(
        self,
        lines: list[str],
        start: int,
        end: int,
        tokens: list[Token],
        env: dict[str, Any],
        inline_done: bool = False,
    ) -> RenderedChunk:
        source = "".join(lines[start:end])
        if not inline_done:
            state = StateCore(source, self._md, env, tokens)
            for rule in self._md.core.ruler.getRules("")[2:]:
                rule(state)
            tokens = state.tokens
        rendered = self._renderer.render(tokens, self._md.options, env)
        chunk = RenderedChunk(
            start_line=start,
            end_line=end,
            source_hash=hashlib.sha256(source.encode("utf-8")).hexdigest(),
            html=rendered,
            code_blocks=dict(self._renderer.code_blocks),
        )
        return chunk

    def _set_base_dir(self, base_dir: Optional[Path]) -> None:
        self._renderer.base_dir = (base_dir or Path.cwd()).resolve()


def _normalize_source(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "\ufffd")


def _needs_global_parse(text: str) -> bool:
    # Forward reference definitions and footnote numbering require document-wide state.
    return "^[" in text or re.search(r"(?m)^[ ]{0,3}\[[^]\n]+\]:", text) is not None


def _iter_block_units(
    md: MarkdownIt, text: str, env: dict[str, Any]
) -> Iterator[list[Token]]:
    """Tokenize one top-level block without retaining the full token stream."""
    state = StateBlock(text, md, env, [])
    rules = md.block.ruler.getRules("")
    line = 0
    end_line = state.lineMax
    max_nesting = md.options.maxNesting
    has_empty_lines = False
    while line < end_line:
        state.line = line = state.skipEmptyLines(line)
        if line >= end_line:
            break
        if state.sCount[line] < state.blkIndent:
            break
        if state.level >= max_nesting:
            state.line = end_line
            break

        token_count = len(state.tokens)
        for rule in rules:
            if rule(state, line, end_line, False):
                break

        state.tight = not has_empty_lines
        line = state.line
        if line - 1 < end_line and state.isEmpty(line - 1):
            has_empty_lines = True
        if line < end_line and state.isEmpty(line):
            has_empty_lines = True
            line += 1
            state.line = line

        if len(state.tokens) > token_count:
            unit = state.tokens[token_count:]
            del state.tokens[token_count:]
            yield unit


def _source_lines(text: str) -> list[str]:
    if not text:
        return []
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _source_size(lines: list[str], start: int, end: int) -> int:
    return len("".join(lines[start:end]).encode("utf-8"))


def _top_level_units(tokens: list[Token]) -> list[list[Token]]:
    units: list[list[Token]] = []
    index = 0
    while index < len(tokens):
        start = index
        if tokens[index].nesting == 1:
            depth = 0
            while index < len(tokens):
                depth += tokens[index].nesting
                index += 1
                if depth == 0:
                    break
        else:
            index += 1
        units.append(tokens[start:index])
    return units
