"""Safe Markdown rendering for issue text shown in the portal.

Issues on a public repository can be written by anyone, so the Markdown parser's raw-HTML support is
switched off (HTML is shown as text, never executed) and only http(s) or portal-internal links survive.
Links to the portal itself become internal.
"""

from __future__ import annotations

import re

import markdown

PORTAL = "https://sruthi-ng.github.io/medical-pump-vv-framework/"


def _parser() -> markdown.Markdown:
    md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists"])
    md.preprocessors.deregister("html_block")
    md.inlinePatterns.deregister("html")
    return md


def render_md(text: str, root: str = "") -> str:
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S)
    out = _parser().convert(text)
    out = out.replace(f'href="{PORTAL}', f'href="{root}')
    return re.sub(r'href="(?!https?://|' + re.escape(root) + r')[^"]*"', 'href="#"', out)
