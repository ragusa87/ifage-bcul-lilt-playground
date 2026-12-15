from ifage_common import ui


def test_header_marks_active_link_and_escapes():
    links = [ui.Link("a", "A & B", "/a?x=1&y=2"), ui.Link("b", "<b>", "/b")]
    html = ui.header(links, active="b", home="/home")
    assert 'href="/a?x=1&amp;y=2">A &amp; B</a>' in html
    assert '<a href="/b" class="active" aria-current="page">&lt;b&gt;</a>' in html
    assert 'class="brand" href="/home"' in html


def test_header_without_active():
    assert "active" not in ui.header([ui.Link("a", "A", "/a")])


def test_portal_links_cover_every_section():
    assert [link.key for link in ui.portal_links()] == ["data", "labels", "slides", "results", "model"]
    assert ui.portal_links("/x")[0].href == "/x/data/"


def test_theme_css_has_light_and_dark_tokens():
    css = ui.theme_css()
    assert "--accent" in css and "prefers-color-scheme: dark" in css and ".site" in css
