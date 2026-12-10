"""Anonymous vector PDF packets rendered directly from semantic problem content."""
from __future__ import annotations

import asyncio
import html
from pathlib import Path
import re
import time
import shutil
import hashlib
import json


from bot.services import contest_problems as problems
from bot.services.contest_store import ordered_items
from bot.services.contest_config import format_time, problem_label
from bot.services.paths import runtime_data_dir

BOOKLET_DIR=runtime_data_dir()/"contests/booklets"
_locks: dict[int,asyncio.Lock]={}


def pdf_filename(name: str) -> str:
    clean=re.sub(r'[\\/:*?"<>|\x00-\x1f]',"_",name).strip(" .") or "contest"
    return clean[:120]+".pdf"


def booklet_html(record,documents) -> str:
    """One printable semantic HTML document; no statement screenshots."""
    from bs4 import BeautifulSoup
    from bot.services.html_render import build_html
    name=html.escape(record["spec"].name)
    spec=record["spec"]
    cover=f'<section class="cover"><h1>{name}</h1><p>{format_time(spec.start_at)}（北京时间）</p><p>{spec.duration} min · 共 {len(documents)} 题</p><p>私聊 /current A 看题，/submit A 思路 提交。</p></section>'
    sections=[cover]
    for index,document in enumerate(documents,1):
        page=BeautifulSoup(build_html(title=problem_label(index)+" 题",blocks=document.statement_blocks,
            meta_items=[("时间",document.time_limit),("空间",document.memory_limit)]),"html.parser")
        card=page.select_one('.card')
        for footer in card.select('.footer'): footer.decompose()
        card['class']=['problem']
        sections.append(str(card))
    base=BeautifulSoup(build_html(title=record['spec'].name,blocks=[]),"html.parser")
    base.body.clear()
    for fragment in sections:
        base.body.append(BeautifulSoup(fragment,"html.parser"))
    css=base.new_tag('style')
    css.string='\n        @page{size:A4;margin:16mm 15mm 18mm}body{padding:0;background:white;font-size:15px;line-height:1.75;color:#17233b}\n        .cover{min-height:240mm;padding:45mm 8mm;break-after:page}.cover h1{font-size:30px}\n        .problem{break-before:page;overflow:visible}.problem h1{font-size:25px}.problem h2{break-after:avoid-page}\n        p{white-space:pre-wrap;orphans:3;widows:3}pre,table,.note{break-inside:avoid-page}\n        img{max-height:230mm;object-fit:contain;break-inside:avoid-page}pre{white-space:pre-wrap;overflow:visible;font-size:12px}\n        .meta-row{margin-bottom:20px}.footer{display:none}mjx-container{max-width:100%;overflow:visible}\n    '
    base.head.append(css)
    return str(base)


async def render_booklet(record) -> Path:
    cid=record["id"]
    async with _locks.setdefault(cid,asyncio.Lock()):
        directory=BOOKLET_DIR/str(cid)
        path=directory/"booklet-v2.pdf"
        if path.is_file() and path.read_bytes()[:5]==b"%PDF-":
            return path
        if not record["official_order"]:
            raise ValueError("Official problem order has not been assigned")
        documents=[await problems.prepare_problem(cid,item) for item in ordered_items(record,official=True)]
        document=booklet_html(record,documents)
        directory.mkdir(parents=True,exist_ok=True)
        (directory/"booklet.html").write_text(document,encoding="utf-8")
        temporary=directory/"booklet.tmp.pdf"
        from playwright.async_api import async_playwright
        from bot.services.html_render import _render_lock,_mathjax_bundle
        mathjax=await _mathjax_bundle()
        try:
            async with _render_lock:
                async with async_playwright() as p:
                    browser=await p.chromium.launch(args=["--no-sandbox","--disable-setuid-sandbox","--disable-gpu"])
                    try:
                        page=await browser.new_page()
                        await page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(("file:","data:")) else route.abort())
                        document=re.sub(r'<script[^>]+src="[^"]*mathjax[^"]*"[^>]*></script>',"",document,flags=re.I)
                        await page.set_content(document,wait_until="domcontentloaded",timeout=60000)
                        await page.add_script_tag(content=mathjax)
                        await page.wait_for_function("window.MATHJAX_READY === true",timeout=45000)
                        await page.evaluate("async()=>{await document.fonts.ready;await MathJax.typesetPromise();await Promise.all(Array.from(document.images).map(i=>i.decode()))}")
                        await page.pdf(path=str(temporary),format="A4",print_background=True,prefer_css_page_size=True,
                            display_header_footer=True,header_template='<span></span>',
                            footer_template='<div style="font-size:9px;text-align:center;width:100%;color:#777"><span class="pageNumber"></span> / <span class="totalPages"></span></div>')
                    finally:
                        await browser.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return path


async def upload_group_booklet(bot,group_id: str,path: Path,name: str,*,contest_id: int|None=None):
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
    filename=pdf_filename(name)
    before=set()
    if contest_id is not None:
        try:
            listing=await bot.call_api("get_group_files_by_folder",group_id=int(group_id),folder_id=folder)
            before={str(item['file_id']) for item in (listing or {}).get('files',[]) if item.get('file_id')}
        except Exception:
            pass
        _remember_file(contest_id,group_id,folder,filename,None,0)
    result=await bot.call_api("upload_group_file",group_id=int(group_id),file=str(path.resolve()),name=filename,folder_id=folder)
    if contest_id is not None:
        file=result if isinstance(result,dict) and result.get('file_id') else None
        if file is None:
            try:
                listing=await bot.call_api("get_group_files_by_folder",group_id=int(group_id),folder_id=folder)
                candidates=[item for item in (listing or {}).get('files',[]) if item.get('file_name')==filename and str(item.get('file_id','')) not in before]
                if len(candidates)==1: file=candidates[0]
            except Exception:
                pass
        if file:
            _remember_file(contest_id,group_id,folder,filename,str(file['file_id']),int(file.get('busid',file.get('bus_id',0)) or 0))


def _file_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS contest_group_files(
        contest_id INTEGER,group_id TEXT,folder_id TEXT,filename TEXT,file_id TEXT,busid INTEGER,
        uploaded_at INTEGER,deleted INTEGER DEFAULT 0,PRIMARY KEY(contest_id,group_id))""")
    if 'hashes' not in {row['name'] for row in db.execute('PRAGMA table_info(contest_group_files)')}:
        db.execute("ALTER TABLE contest_group_files ADD COLUMN hashes TEXT NOT NULL DEFAULT '[]'")


def _remember_file(cid,gid,folder,name,file_id,busid):
    from bot.services.contest_store import connection
    with connection() as db:
        _file_schema(db)
        db.execute("INSERT OR REPLACE INTO contest_group_files(contest_id,group_id,folder_id,filename,file_id,busid,uploaded_at,deleted) VALUES(?,?,?,?,?,?,?,0)",
            (cid,str(gid),folder,name,file_id,busid,int(time.time())))


def pending_booklet_deletions(record):
    from bot.services.contest_store import connection
    with connection() as db:
        _file_schema(db)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contest_deliveries'").fetchone():
            for row in db.execute("SELECT user_id FROM contest_deliveries WHERE contest_id=? AND event='pdf' AND user_id LIKE 'group:%'",(record['id'],)):
                db.execute("INSERT OR IGNORE INTO contest_group_files(contest_id,group_id,folder_id,filename,file_id,busid,uploaded_at,deleted) VALUES(?,?,?,?,?,?,?,0)",
                    (record['id'],row['user_id'].split(':',1)[1],None,pdf_filename(record['spec'].name),None,0,record['start_at']))
        fingerprints=[hashlib.sha256(path.read_bytes()).hexdigest() for path in (BOOKLET_DIR/str(record['id'])).glob('*.pdf') if path.is_file()]
        if fingerprints:
            db.execute("UPDATE contest_group_files SET hashes=? WHERE contest_id=? AND hashes='[]'",(json.dumps(fingerprints),record['id']))
        return [dict(row) for row in db.execute("SELECT * FROM contest_group_files WHERE contest_id=? AND deleted=0",(record['id'],))]


async def delete_group_booklet(bot,record,reference):
    """Use recorded file IDs; legacy files are bounded by their upload time."""
    from bot.services.contest_store import connection
    gid=int(reference['group_id'])
    if reference['file_id']:
        try:
            await bot.call_api('delete_group_file',group_id=gid,file_id=reference['file_id'],busid=reference['busid'])
        except Exception as exc:
            info=str(getattr(exc,'info',exc)).lower()
            if not any(term in info for term in ('file not found','file does not exist','文件不存在')):
                raise
        with connection() as db:
            _file_schema(db)
            db.execute('UPDATE contest_group_files SET deleted=1 WHERE contest_id=? AND group_id=?',(record['id'],reference['group_id']))
        return
    folder=reference['folder_id']
    if not folder:
        root=await bot.call_api('get_group_root_files',group_id=gid)
        folder=next((str(item['folder_id']) for item in (root or {}).get('folders',[]) if item.get('folder_name')=='contest'),None)
    candidates=[]
    if folder:
        listing=await bot.call_api('get_group_files_by_folder',group_id=gid,folder_id=folder)
        if not isinstance(listing,dict) or not isinstance(listing.get('files'),list):
            raise RuntimeError('The QQ bridge did not return a file list')
        files=listing['files']
        if reference['file_id']:
            candidates=[item for item in files if str(item.get('file_id'))==reference['file_id']]
        else:
            for item in files:
                if item.get('file_name')!=reference['filename']: continue
                timestamp=float(item.get('upload_time',item.get('create_time',0)) or 0)
                if timestamp>1e11: timestamp/=1000
                if not timestamp:
                    raise RuntimeError('Cannot safely identify the old PDF without its file ID or upload time')
                if record['created_at']-60<=timestamp<=record['deleted_at']:
                    candidates.append(item)
        for item in candidates:
            if not reference['file_id']:
                # Legacy uploads did not record file IDs. Compare the actual
                # PDF before deletion, so a reused/sanitized filename cannot
                # delete another contest's file.
                known=set(json.loads(reference.get('hashes','[]')))
                known.update(hashlib.sha256(path.read_bytes()).hexdigest() for path in (BOOKLET_DIR/str(record['id'])).glob('*.pdf') if path.is_file())
                if not known:
                    raise RuntimeError('The original PDF is unavailable; cannot safely identify a legacy upload')
                location=await bot.call_api('get_group_file_url',group_id=gid,file_id=str(item['file_id']),busid=int(item.get('busid',item.get('bus_id',0)) or 0))
                if not isinstance(location,dict) or not location.get('url'):
                    raise RuntimeError('The QQ bridge did not return a file URL')
                import httpx
                digest=hashlib.sha256()
                size=0
                async with httpx.AsyncClient(timeout=30,follow_redirects=True) as client:
                    async with client.stream('GET',location['url']) as response:
                        response.raise_for_status()
                        async for chunk in response.aiter_bytes():
                            size+=len(chunk)
                            if size>128*1024*1024: raise ValueError('Legacy PDF exceeds safety limit')
                            digest.update(chunk)
                if digest.hexdigest() not in known:
                    continue
            await bot.call_api('delete_group_file',group_id=gid,file_id=str(item['file_id']),busid=int(item.get('busid',item.get('bus_id',reference['busid'])) or 0))
    with connection() as db:
        _file_schema(db)
        db.execute('UPDATE contest_group_files SET deleted=1 WHERE contest_id=? AND group_id=?',(record['id'],reference['group_id']))


def delete_local_booklet(cid: int):
    target=BOOKLET_DIR/str(int(cid))
    if target.is_symlink():
        target.unlink()
    elif target.exists():
        if not target.resolve().is_relative_to(BOOKLET_DIR.resolve()) or target.resolve()==BOOKLET_DIR.resolve():
            raise ValueError('Refusing to remove a redirected contest booklet directory')
        shutil.rmtree(target)
