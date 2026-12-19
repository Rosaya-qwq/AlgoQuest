import asyncio
import importlib
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot
import pytest
from nonebot.exception import FinishedException
from bot.services import judge_queue, image_cache, commands, problem_random
from bot.services.group_config import GroupConfig
from bot.services.help_text import group_help_text,admin_help_text


def test_aliases_are_unambiguous_and_difficulty_shortcuts_are_uniform():
    seen={}
    for canonical,aliases in commands.ALIASES.items():
        for alias in aliases:
            assert len(alias)>=3 and canonical.startswith(alias)
            assert alias not in seen
            seen[alias]=canonical
    for canonical,alias in [('check-in','chk'),('easy','esy'),('medium','med'),('hard','hrd'),('impossible','imp')]:
        assert problem_random.normalize_difficulty(alias.upper())==canonical
        assert problem_random.parse_source_difficulty_args('codeforces '+canonical)[1]==canonical
    for removed in ['ci','mid','m','e','h','i']:
        assert problem_random.normalize_difficulty(removed) is None
    assert commands.matches_command('/init','initialize')
    assert commands.matches_command('/conf','configuration')


def test_three_help_roles_only_superusers_see_queue_and_global_controls():
    normal=group_help_text(GroupConfig(algo_enabled=True))
    admin=admin_help_text(superuser=False)
    superuser=admin_help_text()
    assert '/queue' not in normal and '/queue' not in admin and '/queue' in superuser
    assert '/set rating' not in normal and '/set rating' not in admin and '/set rating' in superuser
    assert '/pass' in admin and '/initialize' not in admin


def test_queue_metadata_is_scoped_and_deleted_when_done(monkeypatch):
    monkeypatch.setattr(judge_queue,'_entries',{})
    first=judge_queue.enter('bot','10001','C000001 A')
    second=judge_queue.enter('other','10002','codeforces medium')
    with judge_queue.bind(first): judge_queue.mark_current('判题中')
    assert [(entry.user_id,entry.state) for entry in judge_queue.snapshot('bot')]==[('10001','判题中')]
    judge_queue.leave(first)
    assert not judge_queue.snapshot('bot')
    assert len(judge_queue.snapshot('other'))==1
    judge_queue.leave(second)


@pytest.mark.parametrize('allowed',[False,True])
def test_queue_command_superuser_only_and_no_submission_text(monkeypatch,allowed):
    try: nonebot.get_driver()
    except ValueError: nonebot.init(driver='~fastapi',log_level='WARNING')
    mod=importlib.import_module('bot.plugins.queue')
    monkeypatch.setattr(judge_queue,'_entries',{})
    token=judge_queue.enter('10000','10001','C000001 A')
    monkeypatch.setattr(mod,'is_superuser',lambda event:allowed)
    names=AsyncMock(return_value='用户名')
    monkeypatch.setattr(mod,'resolve_user_name',names)
    sends=AsyncMock()
    monkeypatch.setattr(mod.queue_cmd,'send',sends)
    async def finish(*args): raise FinishedException
    monkeypatch.setattr(mod.queue_cmd,'finish',finish)
    with pytest.raises(FinishedException):
        asyncio.run(mod.handle_queue(SimpleNamespace(self_id='10000'),SimpleNamespace(user_id=90001)))
    if allowed:
        text=sends.call_args.args[0]
        assert '用户名（10001）' in text and 'C000001 A' in text
    else:
        sends.assert_not_awaited()
        names.assert_not_awaited()
    judge_queue.leave(token)


def test_cache_sweep_bounds_size_preserves_sources_and_reused_images(tmp_path,monkeypatch):
    monkeypatch.setattr(image_cache,'runtime_data_dir',lambda:tmp_path/'data')
    monkeypatch.setenv('ALGOQUEST_IMAGE_CACHE_TTL_SECONDS','300')
    monkeypatch.setenv('ALGOQUEST_IMAGE_CACHE_MAX_MB','1')
    root=tmp_path/'data/submissions/ranklist'
    root.mkdir(parents=True)
    expired=root/'old.png'; expired.write_bytes(b'old')
    fresh=root/'fresh.png';fresh.write_bytes(b'new')
    metadata=root/'snapshot.json';metadata.write_text('{}')
    outside=tmp_path/'source/ping.png';outside.parent.mkdir();outside.write_bytes(b'original')
    link=root/'outside.png';link.symlink_to(outside)
    os.utime(expired,(0,0))
    assert image_cache.cleanup()==1
    assert not expired.exists() and fresh.exists() and metadata.exists() and outside.exists()
    os.utime(fresh,(0,0))
    image_cache.touch_message('[CQ:image,file='+fresh.resolve().as_uri()+']')
    assert image_cache.cleanup()==0
    large=root/'large.png';large.write_bytes(b'x'*1100000);os.utime(large,(1,1))
    assert image_cache.cleanup()==1 and not large.exists()
    assert link.is_symlink() and outside.read_bytes()==b'original'


def test_expired_practice_png_regenerated_from_blocks_without_ai(tmp_path,monkeypatch):
    problem=SimpleNamespace(statement_image=str(tmp_path/'combined.png'),statement_blocks=[{'type':'paragraph','text':'body'}],
        statement_text='body',anonymous=False,source='cf',difficulty='medium',time_limit='1s',memory_limit='256MB')
    from bot.services import html_render
    async def render(document,path):
        assert 'body' in document
        path.write_bytes(b'PNG')
    renderer=AsyncMock(side_effect=render)
    monkeypatch.setattr(html_render,'render_html_to_png',renderer)
    asyncio.run(problem_random.ensure_problem_image(problem))
    asyncio.run(problem_random.ensure_problem_image(problem))
    renderer.assert_awaited_once()


def test_practice_queue_clears_when_model_call_is_cancelled(monkeypatch):
    try: nonebot.get_driver()
    except ValueError: nonebot.init(driver='~fastapi',log_level='WARNING')
    from nonebot.adapters.onebot.v11 import Message
    mod=importlib.import_module('bot.plugins.submission')
    monkeypatch.setattr(judge_queue,'_entries',{})
    monkeypatch.setattr(mod,'is_superuser',lambda event:True)
    monkeypatch.setattr(mod,'get_current_problem',lambda *args,**kwargs:SimpleNamespace(source='cf',key='1A',generated_at='now',statement_image='image.png'))
    monkeypatch.setattr(mod,'read_problem_markdown',lambda problem:'body')
    monkeypatch.setattr(mod,'read_problem_tutorial',lambda problem:'')
    monkeypatch.setattr(mod,'prepare_submission',lambda *args,**kwargs:SimpleNamespace(text='full solution',notice='',referenced_count=0))
    monkeypatch.setattr(mod.submit_cmd,'send',AsyncMock())
    async def run():
        monkeypatch.setattr(mod,'_submit_conditions',{key:asyncio.Condition() for key in mod._QUEUE_KEYS})
        monkeypatch.setattr(mod,'_submit_queues',{key:[] for key in mod._QUEUE_KEYS})
        entered=asyncio.Event()
        async def judge(**kwargs):
            judge_queue.mark_current('判题中')
            entered.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(mod,'review_submission',judge)
        event=SimpleNamespace(user_id=10001,message_id=1,message=Message(),reply=None)
        # The fake problem never fetches a tutorial or calls an AI service.
        problem=mod.get_current_problem('medium')
        problem.tutorial_url=''
        monkeypatch.setattr(mod,'get_current_problem',lambda *args,**kwargs:problem)
        task=asyncio.create_task(mod.handle_submit(SimpleNamespace(self_id='10000'),event,Message('cf med full solution')))
        await asyncio.wait_for(entered.wait(),2)
        entries=judge_queue.snapshot('10000')
        assert len(entries)==1 and entries[0].target=='codeforces medium' and entries[0].state=='判题中'
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert not judge_queue.snapshot('10000') and not mod._submit_queues['cf:medium']
    asyncio.run(run())


@pytest.mark.parametrize('source',['cf','at'])
def test_image_expiration_never_replaces_active_or_buffered_problem(tmp_path,monkeypatch,source):
    from bot.services import aq_rating
    data=tmp_path/'data'
    monkeypatch.setattr(image_cache,'runtime_data_dir',lambda:data)
    monkeypatch.setenv('ALGOQUEST_IMAGE_CACHE_TTL_SECONDS','300')
    monkeypatch.setenv('ALGOQUEST_IMAGE_CACHE_MAX_MB','1')
    for key,path in [('STATE_DIR','codeforces/states'),('RENDERED_DIR','codeforces/rendered'),('ATCODER_STATE_DIR','atcoder/states'),('ATCODER_RENDERED_DIR','atcoder/rendered')]:
        monkeypatch.setattr(problem_random,key,data/path)
    monkeypatch.setattr(aq_rating,'get_problem_rating',lambda *args:1200)
    monkeypatch.setattr(problem_random,'cached_source_rating',lambda *args:None)
    values=[]
    for i in [1,2]:
        directory=problem_random._rendered_dir_for(source)/f'problem_{i}'
        directory.mkdir(parents=True)
        path=directory/'combined.png'
        path.write_bytes(b'current-cache')
        os.utime(path,(1,1))
        values.append(problem_random.RenderedProblem(contest_id=i,index='A' if source=='cf' else f'abc001_{i}',
            source=source,rating=1200,tags=[],original_name='cached',url='https://example.test/task',
            difficulty='easy',statement_image=str(path),samples_image=str(path),generated_at='unchanged',
            statement_text='original statement',statement_blocks=[{'type':'paragraph','text':'original statement'}]))
    problem_random._save_state('easy',dict(zip(['cur_state','next_state'],map(problem_random.asdict,values))),source)
    rank=data/'submissions/ranklist/old.png';rank.parent.mkdir(parents=True);rank.write_bytes(b'old-rank');os.utime(rank,(1,1))
    build=AsyncMock(side_effect=AssertionError('Cache eviction must not pick a new problem'))
    monkeypatch.setattr(problem_random,'_build_random_problem',build)
    async def run():
        for _ in range(3):
            image_cache.cleanup()
            current,upcoming,changed=await problem_random.ensure_difficulty_buffer('easy',source)
            assert not changed
            assert [current.key,upcoming.key]==[item.key for item in values]
            assert [current.generated_at,upcoming.generated_at]==['unchanged','unchanged']
            await problem_random._ensure_buffered_states('easy',set(),source)
        assert all(Path(item.statement_image).is_file() for item in values)
        assert not rank.exists()
        # Even an external/manual loss of PNG must not advance either slot.
        for item in values: Path(item.statement_image).unlink()
        current,upcoming,changed=await problem_random.ensure_difficulty_buffer('easy',source)
        assert not changed and [current.key,upcoming.key]==[item.key for item in values]
        await problem_random._ensure_buffered_states('easy',set(),source)
        assert all(Path(item.statement_image).parent.exists() for item in values)
    asyncio.run(run())
    build.assert_not_awaited()


def test_final_contest_board_survives_ttl_and_size_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOQUEST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ALGOQUEST_IMAGE_CACHE_MAX_MB", "1")
    path = tmp_path / "contests/boards/1/final.png"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x" * 1100000)
    os.utime(path, (0, 0))
    assert image_cache.cleanup() == 0
    assert path.is_file()
