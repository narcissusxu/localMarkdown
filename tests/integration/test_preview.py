from mdreader.preview import PreviewBrowser, PreviewController
from mdreader.theme import LIGHT


def test_empty_preview_defers_markdown_parser(qtbot):
    browser = PreviewBrowser()
    qtbot.addWidget(browser)
    controller = PreviewController(browser)
    controller.schedule("", immediate=True)
    assert controller.renderer is None
    assert not controller._dirty


def test_preview_renders_markdown_immediately(qtbot):
    browser = PreviewBrowser()
    qtbot.addWidget(browser)
    controller = PreviewController(browser)
    controller.set_theme(LIGHT, "Microsoft YaHei UI", "Consolas", 13)
    controller.schedule("# Hello\n\n**world**", immediate=True)
    assert "Hello" in browser.toPlainText()
    assert "world" in browser.toPlainText()


def test_preview_uses_adaptive_delay(qtbot):
    browser = PreviewBrowser()
    qtbot.addWidget(browser)
    controller = PreviewController(browser)
    controller.schedule("one")
    assert controller._timer.interval() == 300
    controller._timer.stop()
    controller._last_render_ms = 150
    controller.schedule("two")
    assert controller._timer.interval() == 800


def test_large_document_reuses_qtext_document(qtbot):
    browser = PreviewBrowser()
    qtbot.addWidget(browser)
    controller = PreviewController(browser)
    controller.set_theme(LIGHT, "Microsoft YaHei UI", "Consolas", 13)
    paragraphs = [f"Paragraph {index} " + "content " * 800 for index in range(45)]
    text = "\n\n".join(paragraphs)
    assert len(text.encode("utf-8")) > 200 * 1024
    controller.schedule(text, immediate=True)
    assert controller._dirty
    qtbot.waitUntil(lambda: not controller._dirty, timeout=20_000)
    document = browser.document()
    first_count = len(controller._chunks)
    changed = text.replace("Paragraph 0", "Paragraph zero", 1)
    controller.schedule(changed, immediate=True)
    qtbot.waitUntil(lambda: not controller._dirty, timeout=20_000)
    assert browser.document() is document
    assert len(controller._chunks) == first_count
    assert "Paragraph zero" in browser.toPlainText()


def test_large_preview_keeps_only_a_sliding_window(qtbot):
    browser = PreviewBrowser()
    qtbot.addWidget(browser)
    browser.resize(800, 600)
    browser.show()
    controller = PreviewController(browser)
    controller.set_theme(LIGHT, "Microsoft YaHei UI", "Consolas", 13)
    paragraphs = [f"Paragraph {index} " + "content " * 800 for index in range(80)]
    controller.schedule("\n\n".join(paragraphs), immediate=True)
    qtbot.waitUntil(lambda: not controller._dirty, timeout=20_000)

    assert len(controller._chunks) > 3
    assert len(controller._chunk_ranges) == 3
    assert controller._loaded_start == 0
    controller.set_scroll_ratio(1.0)
    assert controller._loaded_start + len(controller._chunk_ranges) == len(controller._chunks)
    assert "Paragraph 79" in browser.toPlainText()
    controller.set_scroll_ratio(0.0)
    qtbot.waitUntil(lambda: controller._pending_native_ratio is None)
    assert controller._loaded_start == 0
    assert "Paragraph 0" in browser.toPlainText()
    bar = browser.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0)
    bar.setValue(bar.maximum())
    assert controller._loaded_start == 1
    assert len(controller._chunk_ranges) == 3


def test_large_preview_cancels_outdated_render(qtbot):
    browser = PreviewBrowser()
    qtbot.addWidget(browser)
    controller = PreviewController(browser)
    controller.set_theme(LIGHT, "Microsoft YaHei UI", "Consolas", 13)
    old_text = ("old paragraph\n\n" * 16_000)
    new_text = ("new paragraph\n\n" * 16_000)

    controller.schedule(old_text, immediate=True)
    controller.schedule(new_text, immediate=True)
    qtbot.waitUntil(lambda: not controller._dirty, timeout=20_000)

    assert "new paragraph" in browser.toPlainText()
    assert "old paragraph" not in browser.toPlainText()
