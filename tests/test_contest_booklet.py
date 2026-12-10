import asyncio
from dataclasses import asdict
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image,ImageDraw
import pytest

from bot.services import contest_booklet as booklet,contest_problems as pools
from bot.services.contest_config import ContestSpec


@pytest.fixture(autouse=True)
def isolated_file_ledger(monkeypatch,tmp_path):
    from bot.services import contest_store
    monkeypatch.setattr(contest_store,"CONTEST_DB_PATH",tmp_path/"ledger.sqlite3")


def record():
    return {"id":99,"spec":ContestSpec('蓝毛杯#0',1200),"official_order":["cf:secret1","at:secret2"],
            "items":[{"uid":"cf:secret1"},{"uid":"at:secret2"}]}


def statement(path,width,height,text):
    image=Image.new("RGB",(width,height),"white")
    draw=ImageDraw.Draw(image)
    for y in range(20,height,160):
        draw.text((30,y),f"{text} -- line {y}",fill="black")
    image.save(path)


def document(text="A statement with $x^2$."):
    return SimpleNamespace(statement_blocks=[{"type":"paragraph","text":text}],time_limit="1 s",memory_limit="256 MB")


def test_packet_is_one_semantic_document_without_difficulty_or_source():
    rec=record()
    rec["spec"]=ContestSpec('<script>alert(1)</script>',1200)
    html=booklet.booklet_html(rec,[document(),document("second problem")])
    assert '<script>alert(1)</script>' not in html and '&lt;script&gt;' in html
    assert 'A 题' in html and 'B 题' in html
    assert 'secret1' not in html and 'secret2' not in html
    assert '<img' not in html and 'check-in' not in html and 'Codeforces Practice' not in html
    assert '$x^2$' in html and 'second problem' in html
    assert booklet.pdf_filename("蓝毛杯#0")=="蓝毛杯#0.pdf"
    assert "/" not in booklet.pdf_filename("../bad/name")


def test_group_file_upload_creates_contest_folder_and_preserves_filename(tmp_path):
    calls=[]
    async def api(api_name,**kwargs):
        calls.append((api_name,kwargs))
        if api_name=="get_group_root_files":
            return {"folders":[]}
        if api_name=="create_group_file_folder":
            return {"folder_id":"contest-dir"}
    bot=SimpleNamespace(call_api=AsyncMock(side_effect=api))
    path=tmp_path/"packet.pdf"
    asyncio.run(booklet.upload_group_booklet(bot,"123",path,"蓝毛杯#0"))
    assert [name for name,_ in calls]==["get_group_root_files","create_group_file_folder","upload_group_file"]
    assert calls[-1][1]["folder_id"]=="contest-dir"
    assert calls[-1][1]["name"]=="蓝毛杯#0.pdf"
    assert calls[-1][1]["file"]==str(path.resolve())


def test_group_folder_create_race_reuses_existing_folder(tmp_path):
    roots=[{"folders":[]},{"folders":[{"folder_name":"contest","folder_id":"other-created"}]}]
    async def api(api_name,**kwargs):
        if api_name=="get_group_root_files":
            return roots.pop(0)
        if api_name=="create_group_file_folder":
            raise RuntimeError("already exists")
    bot=SimpleNamespace(call_api=AsyncMock(side_effect=api))
    asyncio.run(booklet.upload_group_booklet(bot,"123",tmp_path/"packet.pdf","race"))
    assert bot.call_api.call_args.kwargs["folder_id"]=="other-created"


def test_missing_folder_support_does_not_silently_upload_to_root(tmp_path):
    bot=SimpleNamespace(call_api=AsyncMock(return_value={"folders":[]}))
    with pytest.raises(RuntimeError):
        asyncio.run(booklet.upload_group_booklet(bot,"123",tmp_path/"packet.pdf","bad"))
    assert not any(call.args[0]=="upload_group_file" for call in bot.call_api.call_args_list)


def test_real_pdf_is_vector_text_with_math_and_never_uses_statement_png(monkeypatch,tmp_path):
    docs=[document("Long problem. $x^2+1$\n"*100),document("Second problem marker")]
    prepare=AsyncMock(side_effect=docs)
    monkeypatch.setattr(pools,"prepare_problem",prepare)
    monkeypatch.setattr(pools,"render_problem",AsyncMock(side_effect=AssertionError("No PNG pipeline for PDF")))
    monkeypatch.setattr(booklet,"BOOKLET_DIR",tmp_path/"packets")
    monkeypatch.setattr(booklet,"_locks",{})
    result=asyncio.run(booklet.render_booklet(record()))
    data=result.read_bytes()
    assert data.startswith(b"%PDF-") and len(data)>5000
    assert len(re.findall(rb"/Type\s*/Page\b",data))>=3
    assert b'/Subtype /Image' not in data
    assert b'/Type /Font' in data
    assert asyncio.run(booklet.render_booklet(record()))==result
    assert prepare.await_count==2


def test_cached_contest_images_relocate_after_server_data_sync(monkeypatch,tmp_path):
    from bot.services.problem_random import RenderedProblem
    monkeypatch.setattr(pools,"ASSET_DIR",tmp_path)
    monkeypatch.setattr(pools,"_asset_locks",{})
    directory=tmp_path/"1/cf_1A"
    directory.mkdir(parents=True)
    statement(directory/"combined.png",960,500,"cached")
    problem=RenderedProblem(1,"A",733,[],"task","https://example.test","check-in",
        "/old-server/path.png","/old-server/path.png","timestamp",statement_text="statement")
    (directory/"metadata.json").write_text(json.dumps(asdict(problem)))
    item={"uid":"cf:1A","rating":733,"difficulty":"check-in"}
    from bot.services import html_render
    captured=[]
    async def render(html,path,**kwargs):
        captured.append(html)
        statement(path,960,500,"anonymous")
    monkeypatch.setattr(html_render,"render_html_to_png",render)
    result=asyncio.run(pools.render_problem(1,item))
    assert result.statement_image==str(directory/"statement-v2.png") and Path(result.statement_image).is_file()
    assert result.anonymous and result.statement_blocks
    assert "check-in" not in captured[0] and "Codeforces" not in captured[0]



def test_reused_filename_deletion_uses_only_the_recorded_file_id(monkeypatch,tmp_path):
    from bot.services import contest_store as store
    monkeypatch.setattr(store,"CONTEST_DB_PATH",tmp_path/"files.sqlite3")
    booklet._remember_file(1,"111","folder","same.pdf","old-id",102)
    reference=booklet.pending_booklet_deletions({"id":1,"spec":ContestSpec('same',1200),"start_at":1200})[0]
    bot=SimpleNamespace(call_api=AsyncMock())
    asyncio.run(booklet.delete_group_booklet(bot,{"id":1},reference))
    bot.call_api.assert_awaited_once_with('delete_group_file',group_id=111,file_id='old-id',busid=102)
    assert booklet.pending_booklet_deletions({"id":1,"spec":ContestSpec('same',1200),"start_at":1200})==[]


def test_legacy_pdf_deletion_verifies_content_and_keeps_other_same_named_pdf(monkeypatch,tmp_path):
    import httpx
    from bot.services import contest_store as store
    monkeypatch.setattr(store,"CONTEST_DB_PATH",tmp_path/"files.sqlite3")
    monkeypatch.setattr(booklet,"BOOKLET_DIR",tmp_path/"packets")
    directory=booklet.BOOKLET_DIR/'1'
    directory.mkdir(parents=True)
    (directory/'booklet-v1.pdf').write_bytes(b'%PDF-old')
    booklet._remember_file(1,'111','folder','same.pdf',None,0)
    record={'id':1,'spec':ContestSpec('same',1000),'created_at':900,'start_at':1000,'deleted_at':1200}
    reference=booklet.pending_booklet_deletions(record)[0]
    booklet.delete_local_booklet(1)  # Hash audit survives local PDF cleanup/restart.
    removed=[]
    async def api(name,**kwargs):
        if name=='get_group_files_by_folder':
            return {'files':[{'file_id':fid,'file_name':'same.pdf','upload_time':1100,'busid':102} for fid in ['old','new']]}
        if name=='get_group_file_url': return {'url':'https://files.example/'+kwargs['file_id']}
        if name=='delete_group_file': removed.append(kwargs['file_id'])
    original=httpx.AsyncClient
    def response(request): return httpx.Response(200,content=b'%PDF-old' if request.url.path=='/old' else b'%PDF-new')
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(response),**kwargs))
    asyncio.run(booklet.delete_group_booklet(SimpleNamespace(call_api=AsyncMock(side_effect=api)),record,reference))
    assert removed==['old']
