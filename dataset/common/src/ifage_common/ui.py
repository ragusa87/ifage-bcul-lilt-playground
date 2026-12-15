"""Header and theme shared by every page of the dashboard, the model page and the portal."""
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape
from importlib.resources import files

BRAND = "IFAGE metadata extraction"


@dataclass(frozen=True)
class Link:
    key: str
    label: str
    href: str


def portal_links(prefix: str = "") -> tuple[Link, ...]:
    return (
        Link("data", "Dataset", f"{prefix}/data/"),
        Link("labels", "Label locations", f"{prefix}/data/labels"),
        Link("slides", "Slides", f"{prefix}/slides"),
        Link("results", "Results", f"{prefix}/results"),
        Link("model", "Try the model", f"{prefix}/model/"),
    )


def theme_css() -> str:
    return files("ifage_common").joinpath("theme.css").read_text(encoding="utf-8")


def header(links: Sequence[Link], active: str | None = None, home: str = "/") -> str:
    items = "".join(
        f'<a href="{escape(link.href)}"{" class=\"active\" aria-current=\"page\"" if link.key == active else ""}>'
        f"{escape(link.label)}</a>"
        for link in links
    )
    return (f'<header class="site"><a class="brand" href="{escape(home)}">{escape(BRAND)}</a>'
            f'<nav>{items}</nav></header>')
