import mdreader.resources_rc  # noqa: F401
from mdreader.icons import IconManager


def test_svg_icons_are_available_and_recolored(qtbot):
    manager = IconManager()
    for name in ("app", "new", "open", "save", "edit", "eye", "sun", "moon", "hide"):
        assert not manager.icon(name).isNull(), name
    light_icon = manager.icon("open")
    manager.set_color("#A8ADB5")
    dark_icon = manager.icon("open")
    assert not dark_icon.isNull()
    assert light_icon is not dark_icon
