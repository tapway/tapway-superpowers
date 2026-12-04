#!/usr/bin/env python3
"""Render every Mermaid block in Markdown files and fail the ones hard to read.

GitHub scales a diagram down to the page column (about 850 px), so a wide diagram
ends up with tiny text. This measures that, finds sequence message text that a
lifeline runs through, and reports blocks that do not parse.

    uv run --with playwright python check_diagrams.py docs/*.md --png /tmp/diagrams
    uv run --with playwright playwright install chromium   # first time only
"""
import argparse
import pathlib
import re
import sys

COLUMN = 850  # px, GitHub Markdown column
FONT = 16  # px, Mermaid default text size
MIN_FONT = 12.0  # px on screen
MERMAID = "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js"
RENDER = """async ([id, code, column]) => {
  const box = document.getElementById('box');
  box.innerHTML = (await mermaid.render(id, code)).svg;
  const svg = box.querySelector('svg');
  const view = svg.viewBox.baseVal;
  svg.style.maxWidth = column + 'px';
  svg.setAttribute('width', Math.min(column, view.width));
  svg.removeAttribute('height');
  // sequence diagrams: message text that a lifeline runs through
  const lines = [...svg.querySelectorAll('line.actor-line')].map(l => l.getBoundingClientRect().x);
  const crossed = [...svg.querySelectorAll('.messageText')].filter(t => {
    const r = t.getBoundingClientRect();
    return lines.some(x => x > r.left + 1 && x < r.right - 1);
  }).map(t => t.textContent);
  return [view.width, crossed];
}"""


def blocks(path):
    text = path.read_text(encoding="utf-8")
    for match in re.finditer(r"^```mermaid[ \t]*\n(.*?)^```", text, re.S | re.M):
        yield text.count("\n", 0, match.start()) + 1, match.group(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=pathlib.Path)
    parser.add_argument("--png", type=pathlib.Path, help="save each diagram as PNG here")
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    if args.png:
        args.png.mkdir(parents=True, exist_ok=True)
    total = failed = 0
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": COLUMN + 30, "height": 900})
        page.set_content(
            f'<body style="margin:0;background:#fff"><div id="box"></div><script src="{MERMAID}"></script>'
        )
        page.wait_for_function("window.mermaid")
        page.evaluate("mermaid.initialize({startOnLoad: false})")
        for path in args.files:
            for line, code in blocks(path):
                total += 1
                where = f"{path}:{line}"
                try:
                    width, crossed = page.evaluate(RENDER, [f"d{total}", code, COLUMN])
                except Exception as error:  # a parse error must not stop the run
                    failed += 1
                    print(f"FAIL  {where}  does not render: {str(error).splitlines()[0]}")
                    continue
                size = FONT * min(1.0, COLUMN / width)
                ok = size >= MIN_FONT and not crossed
                failed += not ok
                print(f"{'ok  ' if ok else 'FAIL'}  {where}  width {width:.0f}px, text {size:.1f}px")
                for text in crossed:
                    print(f"      a lifeline runs through: {text}")
                if args.png:
                    page.locator("#box svg").screenshot(path=str(args.png / f"{path.stem}_L{line}.png"))
        browser.close()
    print(f"{total} diagrams, {failed} failed (text under {MIN_FONT:.0f}px, or crossed by a lifeline)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
