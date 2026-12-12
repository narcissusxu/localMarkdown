from mdreader.theme import DARK, LIGHT, contrast_ratio, preview_stylesheet


def test_text_contrast_meets_prd_minimum():
    for colors in (LIGHT, DARK):
        assert contrast_ratio(colors["text"], colors["base"]) >= 4.5
        assert contrast_ratio(colors["secondary"], colors["base"]) >= 4.5
        assert contrast_ratio(colors["text"], colors["panel"]) >= 4.5
        assert contrast_ratio(colors["secondary"], colors["panel"]) >= 4.5


def test_preview_font_sizes_are_linked():
    css = preview_stylesheet(LIGHT, "Microsoft YaHei UI", "Consolas", 13)
    assert "font-size: 13pt" in css
    assert "font-size: 12pt" in css
    small = preview_stylesheet(DARK, "Microsoft YaHei UI", "Consolas", 10)
    assert "font-size: 10pt" in small
