"""Check the example diagrams against the native judge and export an offline gallery."""

from argparse import ArgumentParser
from html import escape
from io import BytesIO
from pathlib import Path
import subprocess
from urllib.parse import quote

from PIL import Image

from bot.services import mines
from bot.services.mines_examples import CATALOG, CLUES, FIELDS, ANNOTATED, Panel, indices
from bot.services.mines_example_render import TITLES, example_png

# Position.h uses different bank tokens for a displayed tag and a minus offset.
TOKENS = dict(zip("V M N L W P X E K X' W' E' MN MX NX LM".split(), "OMNGTSZIXYRHABCD", strict=True))


def verify(label: str, panel: Panel) -> None:
    tokens = ["q"] * 25
    for i in indices(panel.mines):
        tokens[i] = "f"
    for coord, tag, _ in panel.clues:
        (i,) = indices(coord)
        if tokens[i] != "q":
            raise ValueError(f"{label} {coord} is not a free square")
        tokens[i] = TOKENS[tag or label]

    def reveal(cells):
        p = mines.Puzzle(label, 5, 0, tokens.count("f"), "".join(cells), False)
        return mines.judge(p, p.initial, "show").board.cells

    bad_field = label in FIELDS and panel.invalid
    try:
        shown = reveal(tokens)
    except subprocess.CalledProcessError as exc:
        if bad_field and "inconsistent position" in exc.stderr:
            return
        raise
    if bad_field:
        raise ValueError(f"{label} {panel.title} should violate the field rule")
    possible = [shown]
    # Both signs of a liar clue are legal. Never mark either as a mistake.
    if "G" in tokens or "D" in tokens:
        possible.append(reveal("".join(tokens).replace("G", "L").replace("D", "E")))
    for j, (coord, tag, value) in enumerate(panel.clues):
        (i,) = indices(coord)
        displayed = value + (":" + tag if tag else "")
        valid = any(board[i] == displayed for board in possible)
        if valid == (panel.invalid and j == 0):
            raise ValueError(
                f"{label} {panel.title} at {coord}: {displayed}, judge {[b[i] for b in possible]}"
            )


def gallery() -> str:
    sections = []
    for heading, rules in (("线索", CLUES), ("场地", FIELDS), ("逐格标注", ANNOTATED)):
        buttons = []
        for label in rules:
            name = escape(label)
            buttons.append(
                f'<button data-src="{quote(label)}.png" data-name="{name}">{name}　{TITLES[label]}</button>'
            )
        sections.append(f"<h2>{heading}</h2><section>{''.join(buttons)}</section>")
    return (
        """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>扫雷 · 单规则示例</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#080c10;color:#fff;font:16px "Microsoft YaHei",sans-serif}
main{max-width:1390px;display:grid;grid-template-columns:365px 1fr;gap:26px;margin:auto;padding:20px}
h1{font-size:23px;margin:6px 0}h2{font-size:15px;color:#aabfcd;margin:18px 0 7px}
section{display:grid;grid-template-columns:repeat(2,1fr);gap:5px}
button{color:white;background:#16212a;border:1px solid transparent;text-align:left;cursor:pointer;
font:inherit;font-size:15px;border-radius:6px;padding:8px 10px}
button:hover,button[aria-pressed=true]{border-color:#62edff;color:#62edff;background:#114352}
p{color:#aabfcd;font-size:14px}nav{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
img{display:block;max-height:calc(100vh - 92px);max-width:100%;margin:auto}
@media(max-width:850px){main{grid-template-columns:1fr;padding:12px}article{grid-row:1}img{max-height:none}}
</style>
<main><aside><h1>扫雷 · 单规则示例</h1><p>用左右方向键切换，点击图片查看原图。</p>
"""
        + "".join(sections)
        + """
</aside><article><nav><button id="prev">上一张</button><span id="counter"></span><button id="next">下一张</button></nav>
<a id="full" target="_blank"><img id="preview" alt="规则示例"></a></article></main>
<script>
const buttons = [...document.querySelectorAll('section button')];
let current = buttons.findIndex(b => b.dataset.name === "E'");
function show(i) {
  current = (i + buttons.length) % buttons.length;
  buttons.forEach((b,k) => b.setAttribute('aria-pressed',k === current));
  const {name,src} = buttons[current].dataset;
  document.querySelector('#preview').src = document.querySelector('#full').href = src;
  document.querySelector('#counter').textContent = (current+1)+' / '+buttons.length+'　/mines example '+name;
}
buttons.forEach((b,k) => b.onclick = () => show(k));
document.querySelector('#prev').onclick = () => show(current-1);
document.querySelector('#next').onclick = () => show(current+1);
document.onkeydown = e => { if(e.key==='ArrowLeft')show(current-1); if(e.key==='ArrowRight')show(current+1); };
show(current);
</script></html>"""
    )


def build(output: Path | None = None):
    if output:
        output.mkdir(parents=True, exist_ok=True)
    total = mistakes = 0
    for label, cases in CATALOG.items():
        for panel in cases:
            verify(label, panel)
            total += 1
            mistakes += panel.invalid
        content = example_png(label)
        with Image.open(BytesIO(content)) as image:
            image.verify()
        if output:
            (output / (label + ".png")).write_bytes(content)
        print(f"[mines example] {label} {len(cases)} panels OK", flush=True)
    if output:
        (output / "index.html").write_text(gallery(), encoding="utf-8")
    print(f"{len(CATALOG)} rules, {total} panels, {mistakes} invalid examples")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Also export the PNGs and a standalone index.html")
    build(parser.parse_args().output)
