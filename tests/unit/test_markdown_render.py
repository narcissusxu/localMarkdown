from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QImage

from mdreader.image_resources import ImageResourceCache
from mdreader.markdown_render import MarkdownRenderer


def test_prd_markdown_elements_use_qt_fragments() -> None:
    source = """# 标题

**粗体** *斜体* ~~删除~~ `code`

> 引用

- 项目一
- 项目二

1. 第一
2. 第二

| 左 | 右 |
| :- | -: |
| A | B |

[链接](https://example.com)

---
"""
    rendered = MarkdownRenderer().render(source)
    for tag in (
        "h1", "strong", "em", "s", "code", "blockquote", "ul", "ol",
        "li", "table", "thead", "tbody", "tr", "th", "td", "a", "hr",
    ):
        assert f"<{tag}" in rendered
    assert 'href="https://example.com"' in rendered
    assert "<html" not in rendered
    assert "<body" not in rendered


def test_raw_html_is_escaped() -> None:
    rendered = MarkdownRenderer().render(
        '<script>alert("x")</script>\n\n行内 <img src=x onerror=alert(1)> 与 <b>文字</b>'
    )
    assert "<script" not in rendered
    assert "<img" not in rendered
    assert "<b>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "&lt;img src=x onerror=alert(1)&gt;" in rendered
    assert "&lt;b&gt;文字&lt;/b&gt;" in rendered


def test_dangerous_links_never_become_anchors() -> None:
    for scheme in ("javascript", "vbscript", "data"):
        rendered = MarkdownRenderer().render(f"[危险]({scheme}:alert(1))")
        assert not re.search(rf'href=["\']{scheme}:', rendered, re.IGNORECASE)
        assert "<a " not in rendered
    safe = MarkdownRenderer().render("[安全](https://example.com/a?b=1&c=2)")
    assert '<a href="https://example.com/a?b=1&amp;c=2">安全</a>' in safe


def test_fenced_code_has_language_and_limited_pygments_colors() -> None:
    renderer = MarkdownRenderer()
    rendered = renderer.render('```python\n# comment\ndef hello():\n    return "世界"\n```')
    assert '<div class="code-language">python</div>' in rendered
    assert '<code class="language-python"' in rendered
    assert "font-family:Consolas,monospace" in rendered
    assert '<span style="color:#008000"># comment</span>' in rendered
    dark = MarkdownRenderer(dark=True).render('```python\n# comment\n```')
    assert '<span style="color:#6a9955"># comment</span>' in dark
    renderer.set_dark(True)
    assert "#1e1e1e" in renderer.render('```python\npass\n```')


def test_unknown_language_is_plain_text_and_plain_fence_is_not_guessed() -> None:
    source = "def hello():\n    return 'not highlighted'\n"
    unknown = MarkdownRenderer().render(f"```language-that-does-not-exist\n{source}```")
    plain = MarkdownRenderer().render(f"```\n{source}```")
    assert '<code class="language-language-that-does-not-exist"' in unknown
    assert "def hello():" in unknown
    assert '<span style="color:' not in unknown
    assert '<span style="color:' not in plain


def test_task_lists_are_static_symbols_without_inputs() -> None:
    rendered = MarkdownRenderer().render("- [ ] 未完成\n- [x] 已完成\n- [X] 也完成")
    assert "☐ 未完成" in rendered
    assert rendered.count("☑ ") == 2
    assert "<input" not in rendered
    assert "checkbox" not in rendered


def test_footnotes_keep_links_and_use_qt_supported_wrapper() -> None:
    rendered = MarkdownRenderer().render("正文[^note]\n\n[^note]: 脚注内容")
    assert '<sup class="footnote-ref"><a href="#fn1" id="fnref1">[1]</a></sup>' in rendered
    assert '<li id="fn1" class="footnote-item">' in rendered
    assert "脚注内容" in rendered
    assert '<div class="footnotes">' in rendered
    assert "<section" not in rendered


def test_missing_and_remote_images_are_placeholders(tmp_path: Path) -> None:
    missing = MarkdownRenderer().render("![替代](<缺失 & 图片.png>)", tmp_path)
    remote = MarkdownRenderer().render("![远程](https://example.com/a.png)")
    dangerous = MarkdownRenderer().render("![危险](data:image/png;base64,AAAA)")
    for rendered in (missing, remote, dangerous):
        assert "<img" not in rendered
        assert '<span class="image-placeholder">□ ' in rendered
    assert "缺失 &amp; 图片.png" in missing
    assert "https://example.com/a.png" in remote


def test_unicode_and_space_local_image_becomes_file_url(tmp_path: Path) -> None:
    image_path = tmp_path / "目录" / "中文 图片 & 1.png"
    image_path.parent.mkdir()
    image = QImage(3, 2, QImage.Format.Format_ARGB32)
    image.fill(QColor("#336699"))
    assert image.save(str(image_path))

    rendered = MarkdownRenderer().render("![图 & 说明](<目录/中文 图片 & 1.png>)", tmp_path)
    assert "<img" in rendered
    assert 'src="file:///' in rendered
    assert "%20" in rendered
    assert "&amp;" in rendered
    assert 'alt="图 &amp; 说明"' in rendered
    src = re.search(r'src="([^"]+)"', rendered)
    assert src is not None
    assert "中文" not in src.group(1)
    assert " " not in src.group(1)


def test_chunks_respect_size_ranges_and_stable_sha256() -> None:
    paragraphs = [f"段落 {index:02d} " + "字" * 15_000 for index in range(7)]
    source = "\n\n".join(paragraphs)
    renderer = MarkdownRenderer()
    chunks = renderer.render_chunks(source)
    assert len(chunks) > 1
    assert chunks[0].start_line == 0
    assert chunks[-1].end_line == len(source.split("\n"))
    lines = source.splitlines(keepends=True)
    previous_end = 0
    for chunk in chunks:
        assert chunk.start_line == previous_end
        previous_end = chunk.end_line
        chunk_source = "".join(lines[chunk.start_line:chunk.end_line])
        assert len(chunk_source.encode("utf-8")) <= 64 * 1024
        assert chunk.source_hash == hashlib.sha256(chunk_source.encode("utf-8")).hexdigest()
        assert "<html" not in chunk.html
        assert "<body" not in chunk.html
    assert [(c.start_line, c.end_line, c.source_hash, c.html) for c in chunks] == [
        (c.start_line, c.end_line, c.source_hash, c.html)
        for c in renderer.render_chunks(source)
    ]


def test_chunks_never_split_fence_table_or_list() -> None:
    fence = "```text\n" + "f" * 20_000 + "\n```"
    table = "|标题|\n|---|\n|" + "t" * 20_000 + "|"
    task_list = "- 项目 " + "l" * 20_000
    source = "\n\n".join([fence, table, task_list] * 2)
    chunks = MarkdownRenderer().render_chunks(source)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.html.count("<pre") == chunk.html.count("</pre>")
        assert chunk.html.count("<table") == chunk.html.count("</table>")
        assert chunk.html.count("<ul") == chunk.html.count("</ul>")


def test_oversized_single_block_is_kept_intact() -> None:
    source = "```text\n" + "x" * (70 * 1024) + "\n```"
    chunks = MarkdownRenderer().render_chunks(source)
    assert len(chunks) == 1
    assert chunks[0].html.count("<pre") == 1
    assert chunks[0].html.count("</pre>") == 1


def test_chunk_rendering_shares_footnote_environment() -> None:
    source = "引用[^1]\n\n" + "长段落 " + "x" * (70 * 1024) + "\n\n[^1]: 跨块脚注"
    rendered = "".join(chunk.html for chunk in MarkdownRenderer().render_chunks(source))
    assert 'href="#fn1"' in rendered
    assert 'id="fn1"' in rendered
    assert "跨块脚注" in rendered


def test_image_cache_scales_by_dpr_and_invalidates_changed_file(tmp_path: Path) -> None:
    path = tmp_path / "图片 cache.png"
    image = QImage(200, 100, QImage.Format.Format_ARGB32)
    image.fill(QColor("red"))
    assert image.save(str(path))
    cache = ImageResourceCache()
    url = QUrl.fromLocalFile(str(path))

    first = cache.load(url, max_width=50, dpr=2.0)
    assert not first.isNull()
    assert (first.width(), first.height()) == (100, 50)
    assert first.devicePixelRatio() == 2.0
    second = cache.load(url, max_width=50, dpr=2.0)
    assert second.cacheKey() == first.cacheKey()

    image.fill(QColor("blue"))
    assert image.save(str(path))
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    changed = cache.load(url, max_width=50, dpr=2.0)
    assert changed.cacheKey() != first.cacheKey()
    cache.clear()
    reloaded = cache.load(url, max_width=50, dpr=2.0)
    assert reloaded.cacheKey() != changed.cacheKey()


def test_image_cache_accepts_qtext_document_local_urls(tmp_path: Path) -> None:
    png_path = tmp_path / "中文 图片.png"
    image = QImage(200, 100, QImage.Format.Format_ARGB32)
    image.fill(QColor("red"))
    assert image.save(str(png_path))
    svg_path = tmp_path / "中文 矢量.svg"
    svg_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
        '<rect width="200" height="100" fill="blue"/></svg>',
        encoding="utf-8",
    )

    cache = ImageResourceCache()
    for path in (png_path, svg_path):
        url = QUrl(str(path).replace("\\", "/"))
        assert url.scheme().lower() != "file"
        loaded = cache.load(url, max_width=50, dpr=1.0)
        assert not loaded.isNull()
        assert (loaded.width(), loaded.height()) == (50, 25)
        assert loaded.cacheKey() != cache._placeholder(1.0).cacheKey()


def test_image_cache_returns_generated_placeholder_for_failures(tmp_path: Path) -> None:
    cache = ImageResourceCache()
    remote = cache.load(QUrl("https://example.com/a.png"), 100, 1.5)
    assert not remote.isNull()
    assert remote.width() == remote.height() == 48

    corrupt_path = tmp_path / "broken.png"
    corrupt_path.write_bytes(b"not an image")
    corrupt = cache.load(QUrl.fromLocalFile(str(corrupt_path)), 100, 1.0)
    missing = cache.load(QUrl.fromLocalFile(str(tmp_path / "missing.png")), 100, 1.0)
    assert not corrupt.isNull()
    assert not missing.isNull()
    assert corrupt.width() == corrupt.height() == 32
    assert missing.width() == missing.height() == 32
