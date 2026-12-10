"""Paginated, anonymous contest PDF packets from pre-rendered statement images."""
from __future__ import annotations

import asyncio
import html
from pathlib import Path
import re

from PIL import Image

from bot.services import contest_problems as problems
from bot.services.contest_store import ordered_items
from bot.services.contest_config import format_time, problem_label
from bot.services.paths import runtime_data_dir

BOOKLET_DIR=runtime_data_dir()/"contests/booklets"
_locks: dict[int,asyncio.Lock]={}


def pdf_filename(name: str) -> str:
    clean=re.sub(r'[\\/:*?"<>|\x00-\x1f]',"_",name).strip(" .") or "contest"
    return clean[:120]+".pdf"


def _image_slices(path: Path,width: int,height: int):
    """Prefer a short blank row near each page edge instead of slicing text."""
    capacity=int((251/186)*width)
    slices=[]
    offset=0
    with Image.open(path) as original:
        gray=original.convert("L")
        while height-offset>capacity:
            cut=offset+capacity
            for y in range(cut-2,max(offset+capacity-96,offset+1),-1):
                histogram=gray.crop((0,y-1,width,y+2)).histogram()
                if sum(histogram[:238])<=width*.01:
                    cut=y
                    break
            slices.append((offset,cut-offset))
            offset=cut
        slices.append((offset,height-offset))
    return slices


def booklet_html(record,images: list[Path]) -> str:
    name=html.escape(record["spec"].name)
    spec=record["spec"]
    pages=[f'''<section class="cover"><h1>{name}</h1><p>{format_time(spec.start_at)}（北京时间）</p>
        <p>时长 {spec.duration}min · 未通过罚时 {spec.penalty}min · 最后 {min(spec.frozen,spec.duration)}min封榜</p>
        <p>共 {len(images)} 题。题目标号区分大小写，依次为 A-Z、a-z。</p>
        <p>私聊 /cur A 看题，/submit A 解题思路 提交。收到提交即参赛。</p>
        <p>请勿在群内提交或公开思路，第二次群内提交会被取消本场资格。</p>
        <p>比赛期间只返回最终判定，不给题解提示。每道题的首次AC计时，未通过的题不计罚时。</p></section>''']
    count=1
    for i,path in enumerate(images,1):
        with Image.open(path) as image:
            width,height=image.size
        if width<=0 or height<=0:
            raise ValueError("Invalid statement image")
        slices=_image_slices(path,width,height)
        total=len(slices)
        if total>150 or count+total>1000:
            raise ValueError("Contest PDF exceeds the page limit")
        label=problem_label(i)
        uri=html.escape(path.resolve().as_uri(),quote=True)
        for page,(offset,length) in enumerate(slices):
            count+=1
            pages.append(f'''<section class="sheet"><header><b>{name}</b><span>{label}题 · {page+1}/{total}</span></header>
                <div class="frame"><div class="slice" style="height:{length*186/width:.6f}mm"><img alt="{label}题题面" src="{uri}" style="top:-{offset*186/width:.6f}mm"></div></div>
                <footer>{name} · {label} · {count}</footer></section>''')
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>'''+name+'''</title><style>
        @page{size:A4;margin:0}*{box-sizing:border-box}html,body{margin:0;padding:0}
        body{font-family:"Noto Sans CJK SC","Noto Sans CJK JP","Microsoft YaHei",sans-serif;color:#142536}
        section{width:210mm;height:297mm;page-break-after:always;overflow:hidden;padding:12mm}
        section:last-child{page-break-after:auto}header{height:14mm;display:flex;align-items:center;justify-content:space-between;font-size:12px;gap:12px}
        header b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}header span{flex-shrink:0}
        .frame{height:251mm;width:186mm;overflow:hidden;position:relative}.slice{width:100%;overflow:hidden;position:relative}.frame img{width:100%;height:auto;position:absolute;left:0}
        footer{height:8mm;line-height:8mm;text-align:center;font-size:10px;color:#627181}
        .cover{padding:36mm 22mm;font-size:16px;line-height:1.9}.cover h1{font-size:30px;overflow-wrap:anywhere}
        </style></head><body>'''+"\n".join(pages)+"</body></html>"


async def render_booklet(record) -> Path:
    cid=record["id"]
    async with _locks.setdefault(cid,asyncio.Lock()):
        directory=BOOKLET_DIR/str(cid)
        path=directory/"booklet-v1.pdf"
        if path.is_file():
            with path.open("rb") as cached:
                if cached.read(5)==b"%PDF-":
                    return path
        if not record["official_order"]:
            raise ValueError("Official problem order has not been assigned")
        images=[]
        for item in ordered_items(record,official=True):
            rendered=await problems.render_problem(cid,item)
            images.append(Path(rendered.statement_image))
        document=booklet_html(record,images)
        directory.mkdir(parents=True,exist_ok=True)
        local=directory/"booklet.html"
        local.write_text(document,encoding="utf-8")
        temporary=directory/"booklet.tmp.pdf"
        from playwright.async_api import async_playwright
        from bot.services.html_render import _render_lock
        try:
            async with _render_lock:
                async with async_playwright() as p:
                    browser=await p.chromium.launch(args=["--no-sandbox","--disable-setuid-sandbox","--disable-gpu"])
                    try:
                        page=await browser.new_page()
                        await page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(("file:","data:")) else route.abort())
                        await page.goto(local.resolve().as_uri(),wait_until="load",timeout=60000)
                        await page.evaluate("async()=>{await document.fonts.ready;await Promise.all(Array.from(document.images).map(i=>i.decode()))}")
                        await page.pdf(path=str(temporary),format="A4",print_background=True,prefer_css_page_size=True)
                    finally:
                        await browser.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return path


async def upload_group_booklet(bot,group_id: str,path: Path,name: str):
    async def find_folder():
        root=await bot.call_api("get_group_root_files",group_id=int(group_id))
        return next((str(folder["folder_id"]) for folder in (root or {}).get("folders",[])
                     if folder.get("folder_name")=="contest" and folder.get("folder_id")),None)
    folder=await find_folder()
    if folder is None:
        try:
            made=await bot.call_api("create_group_file_folder",group_id=int(group_id),name="contest",parent_id="/")
            folder=str(made["folder_id"]) if isinstance(made,dict) and made.get("folder_id") else None
        except Exception:
            # Another event/client may have created the same folder meanwhile.
            folder=await find_folder()
            if folder is None:
                raise
        if folder is None:
            folder=await find_folder()
    if folder is None:
        raise RuntimeError("The QQ bridge did not provide the contest group folder")
    await bot.call_api("upload_group_file",group_id=int(group_id),file=str(path.resolve()),name=pdf_filename(name),folder_id=folder)
