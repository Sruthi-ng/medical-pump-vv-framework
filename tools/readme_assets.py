"""Regenerate README visuals from real outputs (no hand-made images).

  python -m tools.readme_assets --site site

Produces in docs/assets/:
  portal-dashboard.png, portal-requirement.png, portal-bench.png, portal-lifecycle.png  (Playwright)
  terminal.gif  (real output of the narrated SIL demo, the test suite and the traceability gate)
Requires: pip install playwright pillow && python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import functools
import http.server
import re
import subprocess
import sys
import threading
from pathlib import Path

from tools.reqlib import ROOT

ASSETS = ROOT / "docs" / "assets"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def screenshots(site: Path) -> None:
    from playwright.sync_api import sync_playwright

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    handler.log_message = lambda *a: None  # type: ignore[method-assign]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8799), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    shots = {
        "portal-dashboard.png": ("index.html", 1400, 1180),
        "portal-requirement.png": ("req/SRS-104.html", 1400, 1100),
        "portal-module.png": ("req/folder-safety.html", 1400, 900),
        "portal-testcase.png": ("req/TC-104-01.html", 1400, 1300),
        "portal-bench.png": ("bench.html", 1400, 620),
        "portal-lifecycle.png": ("releases/v1.1.0.html", 1400, 700),
        "portal-hazards.png": ("req/folder-risk.html", 1400, 900),
    }
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900}, reduced_motion="reduce", device_scale_factor=1)
        for name, (path, w, h) in shots.items():
            page.set_viewport_size({"width": w, "height": h})
            page.goto(f"http://127.0.0.1:8799/{path}")
            page.wait_for_timeout(500)
            page.screenshot(path=str(ASSETS / name))
            print(f"✅ {name}")
        browser.close()
    srv.shutdown()


def _run(cmd: list[str]) -> list[str]:
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True).stdout
    return [ANSI.sub("", line) for line in out.splitlines()]


def terminal_gif() -> None:
    from PIL import Image, ImageDraw, ImageFont

    demo = [ln for ln in _run([sys.executable, "-m", "pump", "occlusion"]) if ln.strip()]
    tests = _run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider"])
    gate = [
        ln.replace("✅", "OK").replace("❌", "FAIL")
        for ln in _run([sys.executable, "-m", "tools.trace", "check"])
        if ln.startswith("**Result") or "safety-relevant" in ln
    ]
    script: list[tuple[str, str]] = [("$ python -m pump occlusion", "cmd")]
    script += [(ln, "alarm" if "ALARM" in ln else ("fault" if "fault" in ln else "out")) for ln in demo]
    script += [("", "out"), ("$ pytest", "cmd")]
    script += [(ln, "ok" if "passed" in ln else "out") for ln in tests if ln.strip()][-3:]
    script += [("", "out"), ("$ python -m tools.trace check", "cmd")]
    script += [(ln.replace("**", "").lstrip("- "), "ok") for ln in gate]

    width, height, pad, lh = 980, 560, 22, 22
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 15)
    colors = {"cmd": "#4be38a", "out": "#cfe0ea", "alarm": "#ff6b7d", "fault": "#f2c94c", "ok": "#4be38a"}
    frames: list[Image.Image] = []
    durations: list[int] = []

    def render(lines: list[tuple[str, str]], cursor: bool) -> Image.Image:
        img = Image.new("RGB", (width, height), "#0f2230")
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, width - 1, 34), 0, fill="#173246")
        for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            d.ellipse((14 + i * 20, 11, 26 + i * 20, 23), fill=c)
        d.text((width // 2, 17), "SIL bench — infusion pump V&V", fill="#7f9aab", font=font, anchor="mm")
        visible = lines[-((height - 50) // lh) :]
        for i, (text, kind) in enumerate(visible):
            d.text((pad, 46 + i * lh), text[:110], fill=colors[kind], font=font)
        if cursor:
            y = 46 + (len(visible) - 1) * lh
            x = pad + font.getlength(visible[-1][0][:110]) + 4 if visible else pad
            d.rectangle((x, y + 2, x + 8, y + 17), fill="#4be38a")
        return img

    shown: list[tuple[str, str]] = []
    for text, kind in script:
        if kind == "cmd":
            for k in range(2, len(text) + 1, 3):
                frames.append(render([*shown, (text[:k], kind)], True))
                durations.append(45)
            shown.append((text, kind))
            frames.append(render(shown, True))
            durations.append(420)
        else:
            shown.append((text, kind))
            frames.append(render(shown, False))
            durations.append(260 if kind in ("alarm", "fault") else 110)
    durations[-1] = 4000
    frames[0].save(
        ASSETS / "terminal.gif", save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=False
    )
    print(f"✅ terminal.gif ({len(frames)} frames)")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    ap.add_argument("--skip-screens", action="store_true")
    args = ap.parse_args(argv)
    ASSETS.mkdir(parents=True, exist_ok=True)
    if not args.skip_screens:
        screenshots(Path(args.site))
    terminal_gif()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
