"""Security tests: issue text from a public repository must never execute in the portal."""

from __future__ import annotations

from tools.trace.render_md import PORTAL, render_md


def test_raw_html_is_shown_not_executed() -> None:
    out = render_md("<script>alert(1)</script> <img src=x onerror=alert(1)>")
    assert "<script>" not in out and "<img" not in out
    assert "&lt;script&gt;" in out


def test_only_safe_links_survive() -> None:
    out = render_md("[a](javascript:alert(1)) [b](https://example.com) [c](" + PORTAL + "req/SRS-101.html)", "../")
    assert 'href="#"' in out
    assert 'href="https://example.com"' in out
    assert 'href="../req/SRS-101.html"' in out
    assert "javascript:" not in out


def test_markers_removed_and_code_rendered_once() -> None:
    out = render_md("<!-- vv-test: TC-1 -->`Fixes #<n>`")
    assert "vv-test" not in out
    assert "<code>Fixes #&lt;n&gt;</code>" in out
