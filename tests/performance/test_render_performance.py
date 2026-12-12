import time

import psutil
import pytest

from mdreader.preview import PreviewBrowser, PreviewController
from mdreader.theme import LIGHT


@pytest.mark.performance
def test_one_mib_markdown_render_measurement(qtbot, capsys):
    browser = PreviewBrowser()
    qtbot.addWidget(browser)
    controller = PreviewController(browser)
    controller.set_theme(LIGHT, "Microsoft YaHei UI", "Consolas", 13)
    block = "## Section\n\nParagraph with **bold**, `code`, and [link](https://example.com).\n\n- item one\n- item two\n\n"
    text = block * ((1024 * 1024 // len(block.encode("utf-8"))) + 1)
    started = time.perf_counter()
    controller.schedule(text, immediate=True)
    qtbot.waitUntil(lambda: not controller._dirty, timeout=30_000)
    elapsed = time.perf_counter() - started
    rss = psutil.Process().memory_info().rss / (1024 * 1024)
    with capsys.disabled():
        print(f"\n1 MiB render: {elapsed:.3f}s; process RSS: {rss:.1f} MiB; chunks: {len(controller._chunks)}")
    assert len(text.encode("utf-8")) >= 1024 * 1024
    assert browser.document().characterCount() > 0
