#!/usr/bin/env python3
"""Build docs/index.html, the browser-only page for GitHub Pages, from ui/. Run it after changing ui/."""
from pathlib import Path

from webui import build_page

DOCS = Path(__file__).resolve().parent / "docs"


def page():
    return build_page(web=True)


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    (DOCS / ".nojekyll").touch()
    (DOCS / "index.html").write_text(page(), "utf-8", newline="\n")
    print("wrote", DOCS / "index.html")
