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


def record():
    return {"id":99,"spec":ContestSpec('蓝毛杯#0',1200),"official_order":["cf:secret1","at:secret2"],
            "items":[{"uid":"cf:secret1"},{"uid":"at:secret2"}]}


def statement(path,width,height,text):
    image=Image.new("RGB",(width,height),"white")
    draw=ImageDraw.Draw(image)
    for y in range(20,height,160):
        draw.text((30,y),f"{text} -- line {y}",fill="black")
    image.save(path)


def test_packet_paginate_long_statements_and_escape_title(tmp_path):
    first=tmp_path/"first.png"
    second=tmp_path/"second.png"
    statement(first,960,3000,"math statement")
    statement(second,960,500,"second task")
    rec=record()
    rec["spec"]=ContestSpec('<script>alert(1)</script>',1200)
    html=booklet.booklet_html(rec,[first,second])
    assert '<script>' not in html and '&lt;script&gt;' in html
    assert html.count('class="sheet"')==4
    assert "A题" in html and "B题" in html
    assert "secret1" not in html and "secret2" not in html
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


def test_real_pdf_has_cover_and_readable_split_pages_and_reuses_cache(monkeypatch,tmp_path):
    first=tmp_path/"first.png"
    second=tmp_path/"second.png"
    statement(first,960,3000,"long problem")
    statement(second,960,500,"short problem")
    async def render(cid,item):
        return SimpleNamespace(statement_image=str(first if item["uid"].startswith("cf:") else second))
    render_mock=AsyncMock(side_effect=render)
    monkeypatch.setattr(pools,"render_problem",render_mock)
    monkeypatch.setattr(booklet,"BOOKLET_DIR",tmp_path/"packets")
    monkeypatch.setattr(booklet,"_locks",{})
    result=asyncio.run(booklet.render_booklet(record()))
    data=result.read_bytes()
    assert data.startswith(b"%PDF-") and len(data)>5000
    assert len(re.findall(rb"/Type\s*/Page\b",data))==5
    assert b"secret1" not in data and b"secret2" not in data
    assert asyncio.run(booklet.render_booklet(record()))==result
    assert render_mock.await_count==2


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
    result=asyncio.run(pools.render_problem(1,item))
    assert result.statement_image==str(directory/"combined.png") and Path(result.statement_image).is_file()
