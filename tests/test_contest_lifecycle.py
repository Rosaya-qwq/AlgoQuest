import asyncio
from dataclasses import replace
import importlib
import json
from pathlib import Path
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import GroupMessageEvent,PrivateMessageEvent,Message
from nonebot.exception import FinishedException

from bot.services import contest_store as store,contest_play as play,contest_board as board
from bot.services import contest_booklet as booklet,contest_notices as notices,group_config,contest_delivery as dispatch
from bot.services.contest_config import ContestSpec,parse_contest_spec,problem_label,problem_index


def task(index):
    return {"uid":f"cf:{index}A","source":"cf","key":f"{index}A","canonical":f"CF{index}A",
            "url":f"https://example.test/{index}","rating":1000+index*100,"difficulty":"easy","ref":{}}


@pytest.fixture
def game(monkeypatch,tmp_path):
    clock=[1000.]
    monkeypatch.setattr(store,"CONTEST_DB_PATH",tmp_path/"contest.sqlite3")
    monkeypatch.setattr(group_config,"GROUP_CONFIG_PATH",tmp_path/"groups.json")
    monkeypatch.setattr(group_config,"PRIVATE_CONFIG_PATH",tmp_path/"private.json")
    monkeypatch.setattr(store.time,"time",lambda:clock[0])
    monkeypatch.setenv("AQ_INITIAL_RATING","1500")
    spec=ContestSpec("蓝毛杯测试",1200,60,5,(2,0,0,0,0),15)
    record=store.create_contest(spec,bot_id="10000",creator_id="90001")
    record=store.save_prepared(record["id"],[task(1),task(2)],"fixed-test")
    return SimpleNamespace(clock=clock,cid=record["id"],spec=spec,record=record,tmp=tmp_path)


def start(game):
    game.clock[0]=game.spec.start_at
    store.start_due_contests(now=int(game.clock[0]),rng=random.Random(3))
    return store.get_contest(game.cid)


def submit(game,uid,mid,minute,*,index=1,verdict="ACCEPTED",name=None):
    received=game.spec.start_at+minute*60
    row,item,text=play.begin_submission(game.cid,index,bot_id="10000",user_id=str(uid),message_id=mid,
        solution="synthetic outline",received_at=received,display_name=name or f"用户{uid}")
    if verdict is not None:
        play.finish_submission(row["id"],verdict)
    return row


def end(game):
    game.clock[0]=game.spec.end_at
    store.start_due_contests(now=int(game.clock[0]))


def reveal_all(game):
    while True:
        event=board.next_roll_event(game.cid)
        if event:
            board.acknowledge_roll_event(game.cid,event["number"])
            game.clock[0]+=5
        elif board.roll_complete(game.cid):
            return
        else:
            game.clock[0]+=5


def incoming(text,*,uid=101,mid=1,group=None):
    values=dict(time=1000,self_id=10000,post_type="message",message_type="group" if group else "private",
        sub_type="normal" if group else "friend",user_id=uid,message_id=mid,message=Message(text),
        raw_message=text,font=0,sender={"user_id":uid,"nickname":f"蓝毛{uid}"})
    if group:
        values["group_id"]=group
    return (GroupMessageEvent if group else PrivateMessageEvent)(**values)


@pytest.fixture
def plugin(game,monkeypatch):
    try:
        driver=nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi",log_level="WARNING")
        driver=nonebot.get_driver()
    monkeypatch.setattr(driver.config,"superusers",{"90001"})
    mod=importlib.import_module("bot.plugins.contest")
    for name in ("_jobs","_runtime_jobs","_pdf_jobs","_pdf_delivery_jobs","_judge_jobs","_judge_rows","_delivery_alert_jobs","_user_locks","_retry_after","_group_cache","_name_cache","_pending_tables"):
        monkeypatch.setattr(mod,name,{})
    async def api(api_name,**kwargs):
        if api_name=="get_group_list":
            return [{"group_id":111},{"group_id":222},{"group_id":333}]
        if api_name=="get_stranger_info":
            return {"nickname":f"蓝毛{kwargs['user_id']}"}
        if api_name=="get_group_files_by_folder":
            return {"files":[]}
        if api_name=="get_group_root_files":
            return {"folders":[{"folder_name":"contest","folder_id":"folder-contest"}]}
    bot=SimpleNamespace(self_id="10000",call_api=AsyncMock(side_effect=api),send=AsyncMock())
    async def finish(*_):
        raise FinishedException
    for matcher in (mod.contest_cmd,mod.rating_cmd,mod.set_cmd):
        monkeypatch.setattr(matcher,"finish",finish)
    pdf=game.tmp/"packet.pdf"
    pdf.write_bytes(b"%PDF-test")
    monkeypatch.setattr(booklet,"render_booklet",AsyncMock(return_value=pdf))
    monkeypatch.setattr(mod.problems,"judge_submission",AsyncMock(return_value=mod.problems.ContestJudgeResult("INCOMPLETE",False)))
    from bot.services import contest_render
    monkeypatch.setattr(contest_render,"BOARD_DIR",game.tmp/"boards")
    monkeypatch.setattr(booklet,"BOOKLET_DIR",game.tmp/"booklets")
    async def draw(document,path,**kwargs):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(b"mock-png")
    monkeypatch.setattr(contest_render,"render_html_to_png",draw)
    return mod,bot


def test_default_and_explicit_freeze_and_case_sensitive_52_labels():
    base="name:future times:2030/01/02,20:00 difficulty:[1,1,1,1,1]"
    assert parse_contest_spec(base,now=0).frozen==15
    assert parse_contest_spec(base+" frozen:0",now=0).frozen==0
    assert parse_contest_spec(base+" duration:10",now=0).frozen==10
    with pytest.raises(ValueError):
        parse_contest_spec(base+" frozen:61",now=0)
    assert [problem_label(i) for i in [1,26,27,52]]==["A","Z","a","z"]
    assert problem_index("A")==1 and problem_index("a")==27
    with pytest.raises(ValueError):
        problem_index("AA")


@pytest.mark.parametrize('uid,group,visible',[(90001,None,True),(101,None,False),(90001,111,False),(101,111,False)])
def test_only_superuser_private_rank_bypasses_freeze_without_changing_public_board(plugin,game,monkeypatch,uid,group,visible):
    from bs4 import BeautifulSoup
    mod,bot=plugin
    start(game)
    submit(game,101,1,50)
    game.clock[0]=game.spec.start_at+51*60
    group_config.set_group_config(111,group_config.GroupConfig(algo_enabled=True))
    before=board.standings(game.cid)
    assert before[1] and before[0][0]['solved']==0
    send=AsyncMock();monkeypatch.setattr(mod,'_event_notice',send)
    assert asyncio.run(mod.try_rank(bot,incoming('/ranklist C000001',uid=uid,group=group),'C000001'))
    notice=send.await_args.args[2]
    soup=BeautifulSoup(notice.document,'html.parser')
    assert int(soup.select_one('td.solved').text)==int(visible)
    assert ('实时榜' if visible else '封榜中') in notice.summary
    after=board.standings(game.cid)
    # Name resolution may refresh the username; scores and frozen cells stay intact.
    assert after[1]==before[1]
    assert [{k:v for k,v in row.items() if k!='name'} for row in after[0]]==[{k:v for k,v in row.items() if k!='name'} for row in before[0]]
    with store.connection() as db:
        assert not board.is_published(db,game.cid)


def test_time_overlap_and_short_gap_rejected_but_exact_half_hour_allowed(game):
    with pytest.raises(store.ContestError,match="重叠"):
        store.create_contest(replace(game.spec,name="冲突",start_at=1300),bot_id="10000",creator_id="90001")
    with pytest.raises(store.ContestError,match="30分钟"):
        store.create_contest(replace(game.spec,name="太近",start_at=game.spec.end_at+1799),bot_id="10000",creator_id="90001")
    second=store.create_contest(replace(game.spec,name="下一场",start_at=game.spec.end_at+1800),bot_id="10000",creator_id="90001")
    assert second["id"]>game.cid
    listed=store.upcoming_text("10000")
    assert listed.index("蓝毛杯测试")<listed.index("下一场")
    start(game)
    assert store.active_contest("10000")["id"]==game.cid


def test_submit_enrolls_zero_ac_but_views_and_pre_registration_do_not(game):
    store.register(game.cid,bot_id="10000",user_id="999")
    start(game)
    play.participant_contest(game.cid,bot_id="10000",user_id="888")
    submit(game,101,1,10,verdict="WRONG_ANSWER")
    end(game)
    rows,_=board.standings(game.cid)
    assert [row["user_id"] for row in rows]==["101"] and rows[0]["solved"]==0
    assert play.settle_contest(game.cid) is None
    reveal_all(game)
    board.mark_published(game.cid)
    result=play.settle_contest(game.cid)
    assert list(result)==["101"]
    assert result['101']['rank_bonus']==0
    assert result['101']['delta']==result['101']['performance_delta']<0


def test_acm_minute_penalty_only_counts_failures_before_first_ac(game):
    start(game)
    submit(game,101,1,2,verdict="WRONG_ANSWER")
    submit(game,101,2,3,verdict="INCOMPLETE")
    submit(game,101,3,10)
    for mid in range(10,110):
        submit(game,101,mid,12,index=2,verdict="WRONG_ANSWER")
    game.clock[0]=game.spec.start_at+20*60
    rows,_=board.standings(game.cid)
    row=rows[0]
    assert row["solved"]==1 and row["penalty"]==20
    assert row["cells"][1]["wrong"]==100 and row["cells"][1]["penalty"]==0


def test_frozen_board_never_exposes_post_freeze_ac_or_wa(game):
    start(game)
    submit(game,101,1,40)
    submit(game,102,2,44,verdict="WRONG_ANSWER")
    submit(game,102,3,46)
    submit(game,101,4,50,index=2,verdict="WRONG_ANSWER")
    game.clock[0]=game.spec.start_at+55*60
    rows,frozen=board.standings(game.cid)
    assert frozen
    by_id={row["user_id"]:row for row in rows}
    assert by_id["102"]["solved"]==0
    assert by_id["102"]["cells"][0]["hidden"] and by_id["102"]["cells"][0]["pending"]==1
    assert not by_id["102"]["cells"][0]["accepted"] and by_id["102"]["cells"][0]["elapsed"] is None
    assert by_id["101"]["cells"][1]["wrong"]==0 and by_id["101"]["cells"][1]["pending"]==1
    text=board.rank_text(game.cid)
    assert "CF1A" not in text and "?1" in text and "封榜中" in text


def test_resolver_is_bottom_up_durable_and_five_seconds_between_steps(game):
    start(game)
    submit(game,101,1,40)
    submit(game,102,2,46,name="蓝毛")
    submit(game,103,3,50,verdict="WRONG_ANSWER")
    end(game)
    first=board.next_roll_event(game.cid)
    assert first["pair"][0]=="103"  # Lowest tied rank, stable user-id ordering.
    assert board.next_roll_event(game.cid)==first  # Retry/restart reuses the event.
    board.acknowledge_roll_event(game.cid,first["number"])
    assert board.next_roll_event(game.cid) is None
    game.clock[0]+=4.99
    assert board.next_roll_event(game.cid) is None
    game.clock[0]+=.01
    second=board.next_roll_event(game.cid)
    assert second["pair"][0]=="102" and "46min" in second["text"] and "通过了A题" in second["text"]
    assert "名次" in second["text"]
    board.acknowledge_roll_event(game.cid,second["number"])
    assert play.settle_contest(game.cid) is None
    game.clock[0]+=5
    assert board.next_roll_event(game.cid) is None and board.roll_complete(game.cid)
    board.mark_published(game.cid)
    results=play.settle_contest(game.cid)
    assert sum(row["delta"] for row in results.values())<=0
    assert "最终榜" in board.rank_text(game.cid)


def test_uncertain_before_later_ac_blocks_resolver_and_rating(game):
    start(game)
    row=submit(game,101,1,40,verdict="UNCERTAIN")
    submit(game,101,2,50)
    end(game)
    assert not play.ready_for_publication(game.cid)
    assert board.next_roll_event(game.cid) is None
    play.mark_pending(row["id"])
    play.finish_submission(row["id"],"WRONG_ANSWER")
    assert play.ready_for_publication(game.cid)


def test_group_warning_mentions_user_global_dedup_and_second_warning_dq(plugin,game):
    mod,bot=plugin
    start(game)
    submit(game,101,50,3,verdict="UNCERTAIN")
    first=incoming("/submit A outline",uid=101,mid=1,group=111)
    asyncio.run(mod.try_submit(bot,first,"A outline"))
    message=bot.call_api.call_args.kwargs["message"]
    assert any(part.type=="at" and str(part.data["qq"])=="101" for part in message)
    assert "第1次" in str(message)
    before=bot.call_api.await_count
    asyncio.run(mod.try_submit(bot,first,"A outline"))
    assert bot.call_api.await_count==before
    second=incoming("/submit A outline",uid=101,mid=2,group=222)
    asyncio.run(mod.try_submit(bot,second,"A outline"))
    assert "DQ" in str(bot.call_api.call_args.kwargs["message"])
    with store.connection() as db:
        assert store.disqualified(db,game.cid,"101")
    assert board.standings(game.cid)[0]==[]
    with pytest.raises(store.ContestError,match="除名"):
        submit(game,101,3,4)
    end(game)
    assert play.ready_for_publication(game.cid)  # DQ pending reviews cannot block others.


def test_short_private_submit_has_no_id_enrolls_and_sends_only_final_verdict(plugin,game):
    mod,bot=plugin
    start(game)
    asyncio.run(mod.try_submit(bot,incoming("/submit A outline"),"A outline"))
    assert sum(call.args[0]=="send_private_msg" for call in bot.call_api.call_args_list)==1
    assert str(bot.call_api.call_args.kwargs["message"])=="未通过"
    assert store.is_registered(game.cid,"101")


def test_cur_does_not_enroll_and_rank_still_requires_explicit_id(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    png=game.tmp/"statement.png"
    monkeypatch.setattr(mod.problems,"render_problem",AsyncMock(return_value=SimpleNamespace(statement_image=str(png))))
    asyncio.run(mod.try_cur(bot,incoming("/current A"),"A"))
    assert not store.is_registered(game.cid,"101")
    assert asyncio.run(mod.try_rank(bot,incoming("/ranklist"),"")) is False
    assert asyncio.run(mod.try_rank(bot,incoming("/ranklist C000001"),"C000001")) is True


def test_admin_set_rating_does_not_rewrite_started_contest_snapshot(plugin,game):
    mod,bot=plugin
    play.set_account_rating("10000","101",1700,actor_id="90001")
    start(game)
    play.set_account_rating("10000","101",2500,actor_id="90001")
    submit(game,101,1,2)
    with store.connection() as db:
        row=db.execute("SELECT pre_rating FROM registrations WHERE contest_id=? AND user_id='101'",(game.cid,)).fetchone()
    assert row["pre_rating"]==1700
    text=board.rating_text("10000","101")
    assert "2500" in text and "CF≈" in text and "AT≈" in text
    with pytest.raises(FinishedException):
        asyncio.run(mod.handle_set(bot,incoming("/set rating 101 999",uid=102),Message("rating 101 999")))
    assert play.account_rating("10000","101")==2500


def test_creation_and_reminder_times_do_not_backfill_past_notices():
    spec=ContestSpec("notice",200000)
    rec={"id":1,"spec":spec,"created_at":1000,"start_at":spec.start_at,"end_at":spec.end_at,
         "items":[],"official_order":[],"status":"scheduled"}
    assert notices.due_notices(rec,1000)==["created"]
    for kind,offset in [("day",86400),("hour",3600),("five",300)]:
        assert kind not in notices.due_notices(rec,spec.start_at-offset-1)
        assert kind in notices.due_notices(rec,spec.start_at-offset)
        assert kind not in notices.due_notices(rec,spec.start_at-offset+60)
    recent=dict(rec,created_at=spec.start_at-100)
    assert "five" not in notices.due_notices(recent,spec.start_at-90)


def test_group_delivery_selects_only_enabled_members_and_deduplicates(plugin,game):
    mod,bot=plugin
    group_config.set_group_config(111,group_config.GroupConfig(algo_enabled=True))
    group_config.set_group_config(222,group_config.GroupConfig(algo_enabled=True))
    group_config.set_group_config(333,group_config.GroupConfig(algo_enabled=False))
    group_config.set_group_config(444,group_config.GroupConfig(algo_enabled=True))  # Bot is not a member.
    async def run():
        groups=await mod._enabled_groups(bot)
        assert groups==["111","222"]
        await mod._broadcast(bot,game.record,groups,"created","new contest")
        before=bot.call_api.await_count
        await mod._broadcast(bot,game.record,groups,"created","changed retry body")
        assert bot.call_api.await_count==before
    asyncio.run(run())
    sends=[call for call in bot.call_api.call_args_list if call.args[0]=="send_group_msg"]
    assert {call.kwargs["group_id"] for call in sends}=={111,222}


def test_publication_order_final_rank_then_problem_ids_then_rating(plugin,game):
    mod,bot=plugin
    start(game)
    submit(game,101,1,40)
    submit(game,102,2,50)
    end(game)
    # Packet was already uploaded during the contest.
    play.mark_delivery(game.cid,"pdf","group:111")
    play.mark_delivery(game.cid,"pdf-v2","group:111")
    async def run():
        for _ in range(12):
            await mod._maintain_contest(bot,store.get_contest(game.cid),["111"])
            game.clock[0]+=5
            if store.get_contest(game.cid)["maintenance_done"]:
                break
    asyncio.run(run())
    assert store.get_contest(game.cid)["maintenance_done"]
    sent=[str(call.kwargs["message"]) for call in bot.call_api.call_args_list if call.args[0]=="send_group_msg"]
    final=next(i for i,text in enumerate(sent) if "最终榜" in text)
    ids=next(i for i,text in enumerate(sent) if "原题公开" in text)
    rating=next(i for i,text in enumerate(sent) if "Rating结算" in text)
    assert final<ids<rating
    assert not any("CF1A" in text for text in sent[:ids])
    before={uid:play.account_rating("10000",uid) for uid in ["101","102"]}
    assert before=={'101':1483,'102':1363}
    play.settle_contest(game.cid)
    assert {uid:play.account_rating("10000",uid) for uid in before}==before
    with store.connection() as db:
        assert not db.execute("SELECT 1 FROM contest_submissions WHERE solution!=''").fetchone()


def test_real_command_handlers_route_contest_before_private_practice_permissions(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    sub=importlib.import_module("bot.plugins.submission")
    cur=importlib.import_module("bot.plugins.problem_random")
    ranks=importlib.import_module("bot.plugins.ranklist")
    async def finish(*_,**__):
        raise FinishedException
    for matcher in (sub.submit_cmd,cur.cur_cmd,ranks.rank_cmd):
        monkeypatch.setattr(matcher,"finish",finish)
    monkeypatch.setattr(sub,"_reserve_submit_turn",AsyncMock(side_effect=AssertionError("No practice judge queue")))
    monkeypatch.setattr(ranks,"render_user_rank_image",AsyncMock(side_effect=AssertionError("No practice rank")))
    monkeypatch.setattr(mod.problems,"render_problem",AsyncMock(return_value=SimpleNamespace(statement_image=str(game.tmp/"image.png"))))
    with pytest.raises(FinishedException):
        asyncio.run(sub.handle_submit(bot,incoming("/submit A outline"),Message("A outline")))
    assert mod.problems.judge_submission.await_count==1
    with pytest.raises(FinishedException):
        asyncio.run(cur.handle_cur(bot,incoming("/current A"),Message("A")))
    assert mod.problems.render_problem.await_count==1
    with pytest.raises(FinishedException):
        asyncio.run(ranks.handle_rank(bot,incoming("/ranklist C000001"),Message("C000001")))
    assert "实时榜" in str(bot.call_api.call_args.kwargs["message"])


def test_twenty_player_offline_full_lifecycle_uses_perf_rating_and_excludes_dq(plugin,game,monkeypatch):
    mod,bot=plugin
    store.replace_items(game.cid,[task(i) for i in range(1,6)],bot_id="10000")
    for gid in [111,222]:
        group_config.set_group_config(gid,group_config.GroupConfig(algo_enabled=True))
    monkeypatch.setattr(mod,"get_bots",lambda:{"10000":bot})
    start(game)
    for i in range(20):
        uid=100+i
        for index in range(1,6):
            submit(game,uid,index*2,4+index, index=index,verdict="WRONG_ANSWER")
            if index<=i%6:
                submit(game,uid,index*2+1,(18+index if i<10 else 45+index),index=index)
    async def run():
        for _ in range(4):
            await mod._tick(wait=True)
            await asyncio.sleep(0)
        game.clock[0]=game.spec.freeze_at
        await mod._tick(wait=True)
        await mod.try_submit(bot,incoming("/submit A public",uid=119,mid=99,group=111),"A public")
        await mod.try_submit(bot,incoming("/submit A public",uid=119,mid=100,group=222),"A public")
        end(game)
        for _ in range(300):
            await mod._tick(wait=True)
            await asyncio.sleep(0)
            game.clock[0]+=5
            if store.get_contest(game.cid)["maintenance_done"]:
                break
    asyncio.run(run())
    assert store.get_contest(game.cid)["maintenance_done"]
    with store.connection() as db:
        results=json.loads(db.execute("SELECT results FROM contest_settlements WHERE contest_id=?",(game.cid,)).fetchone()[0])
        total=db.execute("SELECT sum(rating) FROM contest_accounts WHERE bot_id='10000'").fetchone()[0]
        assert not db.execute("SELECT 1 FROM contest_submissions WHERE solution!=''").fetchone()
    assert len(results)==19 and "119" not in results
    assert total==20*1500+sum(row["delta"] for row in results.values())
    assert any(row["solved"]==0 for row in results.values())
    assert max(abs(row["delta"]) for row in results.values())<1200
    assert play.account_rating("10000","119")==1500
    group_calls=[call for call in bot.call_api.call_args_list if call.args[0]=="send_group_msg"]
    texts=[str(call.kwargs["message"]) for call in group_calls]
    assert any("封榜中" in text for text in texts) and any("滚榜" in text for text in texts)
    uploads=[call for call in bot.call_api.call_args_list if call.args[0]=="upload_group_file"]
    assert {call.kwargs["group_id"] for call in uploads}=={111,222}


async def until(predicate):
    for _ in range(100):
        if predicate():
            return
        await asyncio.sleep(0)
    assert predicate(), "Task did not reach expected state"


def verdicts(cid):
    with store.connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM contest_submissions WHERE contest_id=? ORDER BY id",(cid,))]


def test_first_ac_cancels_only_later_same_user_problem_without_reply_or_model(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    async def run():
        entered=asyncio.Event()
        release=asyncio.Event()
        calls=[]
        async def judge(cid,item,text):
            calls.append(text)
            if text=="first":
                entered.set()
                await release.wait()
            return mod.problems.ContestJudgeResult("ACCEPTED",True)
        monkeypatch.setattr(mod.problems,"judge_submission",judge)
        first=asyncio.create_task(mod.try_submit(bot,incoming("",mid=1),"A first"))
        await entered.wait()
        later=asyncio.create_task(mod.try_submit(bot,incoming("",mid=2),"A later"))
        other_problem=asyncio.create_task(mod.try_submit(bot,incoming("",mid=3),"B other-problem"))
        other_user=asyncio.create_task(mod.try_submit(bot,incoming("",uid=102,mid=4),"A other-user"))
        await until(lambda:len(mod._judge_jobs)>=3)
        await other_user
        release.set()
        assert all(await asyncio.gather(first,later,other_problem))
        await asyncio.sleep(0)
        assert sorted(calls)==["first","other-problem","other-user"]
        assert not mod._judge_jobs and not mod._judge_rows
        before=bot.call_api.await_count
        await mod.try_submit(bot,incoming("",mid=2),"A duplicate-cancelled")
        assert bot.call_api.await_count==before
    asyncio.run(run())
    rows=verdicts(game.cid)
    assert [row["verdict"] for row in rows]==["ACCEPTED","CANCELLED","ACCEPTED","ACCEPTED"]
    assert rows[1]["solution"]==""
    assert sum(call.args[0]=="send_private_msg" for call in bot.call_api.call_args_list)==3
    assert all(str(call.kwargs["message"])=="AC" for call in bot.call_api.call_args_list if call.args[0]=="send_private_msg")


def test_rejudge_preserves_earlier_uncertain_but_ac_cancels_later_uncertain(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    early=submit(game,101,1,1,verdict="UNCERTAIN")
    accepted=submit(game,101,2,2,verdict=None)
    later=submit(game,101,3,3,verdict="UNCERTAIN")
    another=submit(game,101,4,4,index=2,verdict="UNCERTAIN")
    completion=play.finish_submission(accepted["id"],"ACCEPTED")
    assert completion.cancelled_ids==(later["id"],)
    assert [row["verdict"] for row in verdicts(game.cid)]==["UNCERTAIN","ACCEPTED","CANCELLED","UNCERTAIN"]
    end(game)
    assert not play.ready_for_publication(game.cid)
    monkeypatch.setattr(mod.problems,"judge_submission",AsyncMock(return_value=mod.problems.ContestJudgeResult("ACCEPTED",True)))
    asyncio.run(mod._rejudge(bot,store.get_contest(game.cid)))
    assert mod.problems.judge_submission.await_count==2
    assert play.ready_for_publication(game.cid)
    assert play.submission_cancelled(later["id"])
    rows,_=board.standings(game.cid)
    assert rows[0]["penalty"]==5  # first AC minute 1 + other problem minute 4


@pytest.mark.parametrize("action",["dq","delete"])
def test_dq_and_delete_cancel_inflight_and_queued_judges(plugin,game,monkeypatch,action):
    mod,bot=plugin
    start(game)
    async def run():
        release=asyncio.Event()
        entered=set()
        cancelled=set()
        async def judge(cid,item,text):
            entered.add(text)
            try:
                await release.wait()
            except asyncio.CancelledError:
                cancelled.add(text)
                raise
            return mod.problems.ContestJudgeResult("ACCEPTED",True)
        monkeypatch.setattr(mod.problems,"judge_submission",judge)
        first=asyncio.create_task(mod.try_submit(bot,incoming("",mid=1),"A first"))
        other=asyncio.create_task(mod.try_submit(bot,incoming("",uid=102,mid=2),"A other"))
        await until(lambda:len(entered)==2)
        queued=asyncio.create_task(mod.try_submit(bot,incoming("",mid=3),"B queued"))
        await until(lambda:len(mod._judge_jobs)==3)
        if action=="dq":
            await mod.try_submit(bot,incoming("",mid=4,group=111),"A public")
            await mod.try_submit(bot,incoming("",mid=5,group=222),"A public")
        else:
            # Deletion also tears down preparation/maintenance/PDF jobs.
            for bucket in [mod._jobs,mod._runtime_jobs,mod._pdf_jobs,mod._pdf_delivery_jobs]:
                mod._track(game.cid,release.wait(),bucket=bucket)
            with pytest.raises(FinishedException):
                await mod.handle_contest(bot,incoming("",uid=90001),Message(f"del {store.contest_id(game.cid)}"))
            assert all(game.cid not in bucket for bucket in [mod._jobs,mod._runtime_jobs,mod._pdf_jobs,mod._pdf_delivery_jobs])
        await first
        await queued
        if action=="dq":
            assert cancelled=={"first"} and not other.done()
        else:
            await other
            assert cancelled=={"first","other"}
        release.set()
        await other
        await asyncio.sleep(0)
        assert not mod._judge_jobs
    asyncio.run(run())
    rows=verdicts(game.cid)
    assert [r["verdict"] for r in rows]==(["CANCELLED","ACCEPTED","CANCELLED"] if action=="dq" else ["CANCELLED"]*3)
    play.recover_pending_submissions()
    assert verdicts(game.cid)==rows
    private=[call for call in bot.call_api.call_args_list if call.args[0]=="send_private_msg" and call.kwargs["user_id"]!=90001]
    assert len(private)==(1 if action=="dq" else 0)


def test_real_caller_cancellation_propagates_and_shutdown_recovers_uncertain(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    async def run():
        release=asyncio.Event()
        entered=asyncio.Event()
        async def judge(*args):
            entered.set()
            await release.wait()
        monkeypatch.setattr(mod.problems,"judge_submission",judge)
        parent=asyncio.create_task(mod.try_submit(bot,incoming("",mid=1),"A first"))
        await entered.wait()
        queued=asyncio.create_task(mod.try_submit(bot,incoming("",mid=2),"B second"))
        await until(lambda:len(mod._judge_jobs)==2)
        parent.cancel()
        with pytest.raises(asyncio.CancelledError):
            await parent
        await mod.shutdown()
        with pytest.raises(asyncio.CancelledError):
            await queued
    asyncio.run(run())
    assert {row["verdict"] for row in verdicts(game.cid)}=={"UNCERTAIN"}
    assert not any(call.args[0].startswith("send_") for call in bot.call_api.call_args_list)


def test_gap_checked_in_both_scheduling_directions_and_delete_frees_slot(game):
    later=replace(game.spec,name="远期",start_at=20000)
    record=store.create_contest(later,bot_id="10000",creator_id="90001")
    # Insert an earlier contest, immediately before the existing future one.
    near=replace(game.spec,name="前一场",start_at=later.start_at-3600-1799)
    with pytest.raises(store.ContestError,match="30分钟"):
        store.create_contest(near,bot_id="10000",creator_id="90001")
    exact=store.create_contest(replace(near,start_at=near.start_at-1),bot_id="10000",creator_id="90001")
    assert exact["end_at"]+1800==record["start_at"]
    store.delete_contest(exact["id"],bot_id="10000")
    store.create_contest(replace(near,start_at=near.start_at-1),bot_id="10000",creator_id="90001")


def test_delivery_failure_backoff_persists_and_partial_chunks_do_not_reset(plugin,game):
    mod,bot=plugin
    attempts=[]
    async def api(name,**kwargs):
        attempts.append(str(kwargs["message"]))
        if len(attempts)>=2:
            raise RuntimeError("rejected")
    bot.call_api.side_effect=api
    async def run():
        assert not await mod._broadcast(bot,game.record,["222"],"large","a"*1600+"b"*1600)
        assert attempts==["a"*1600,"b"*1600]
        # A fresh module view / runtime cache cannot bypass the persisted retry.
        mod._retry_after.clear()
        assert dispatch.status(game.cid,"222")=="waiting"
        assert not await mod._broadcast(bot,game.record,["222"],"large","changed")
        assert len(attempts)==2
        for number in [2,3]:
            game.clock[0]+=30
            completed=await mod._broadcast(bot,game.record,["222"],"large","changed")
            assert completed==(number==3)
        assert attempts==["a"*1600]+["b"*1600]*3
    asyncio.run(run())
    assert dispatch.status(game.cid,"222")=="skipped"
    assert not play.delivery_sent(game.cid,"large","group:222")
    assert len(dispatch.pending_alerts("10000"))==1
    assert dispatch.status(game.cid,"222","pdf")=="ready"


def test_permanently_failing_group_does_not_block_rolling_or_perf_rating(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    submit(game,101,1,50)
    submit(game,102,2,52,verdict="WRONG_ANSWER")
    end(game)
    play.mark_delivery(game.cid,"pdf","group:111")
    play.mark_delivery(game.cid,"pdf-v2","group:111")
    async def api(name,**kwargs):
        if kwargs.get("group_id")==222:
            raise RuntimeError("group unavailable")
    bot.call_api.side_effect=api
    monkeypatch.setattr(mod,"get_bots",lambda:{"10000":bot})
    monkeypatch.setattr(mod,"_enabled_groups",AsyncMock(return_value=["111","222"]))
    async def run():
        for _ in range(40):
            await mod._tick(wait=True)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            game.clock[0]+=30
            if store.get_contest(game.cid)["maintenance_done"]:
                break
        for task in list(mod._delivery_alert_jobs.values()):
            await task
        assert store.get_contest(game.cid)["maintenance_done"]
    asyncio.run(run())
    assert play.has_settlement(game.cid)
    assert [play.account_rating('10000',uid) for uid in ['101','102']]==[1483,1268]
    assert dispatch.status(game.cid,"222")=="skipped"
    assert dispatch.status(game.cid,"222","pdf")=="skipped"
    assert not dispatch.pending_alerts("10000")
    good=[str(call.kwargs["message"]) for call in bot.call_api.call_args_list if call.args[0]=="send_group_msg" and call.kwargs["group_id"]==111]
    assert any("滚榜" in msg for msg in good) and any("Rating结算" in msg for msg in good)
    alerts=[str(call.kwargs["message"]) for call in bot.call_api.call_args_list if call.args[0]=="send_private_msg" and call.kwargs["user_id"]==90001]
    assert any("群 222" in msg and "暂停" in msg for msg in alerts)


def test_skip_resume_permissions_and_no_stale_freeze_after_completion(plugin,game):
    mod,bot=plugin
    start(game)
    submit(game,101,1,50)
    end(game)
    async def command(text,uid=90001):
        with pytest.raises(FinishedException):
            await mod.handle_contest(bot,incoming("",uid=uid),Message(text))
    async def run():
        await command("skip-group C000001 111",uid=101)
        assert dispatch.status(game.cid,"111")=="ready"
        await command("skip-group C000001 111")
        assert dispatch.status(game.cid,"111")==dispatch.status(game.cid,"111","pdf")=="skipped"
        with store.connection() as db:
            assert not store.disqualified(db,game.cid,"101")
        reveal_all(game)
        board.mark_published(game.cid)
        play.settle_contest(game.cid)
        store.mark_maintenance_done(game.cid)
        await command("resume-group C000001 111")
        assert not store.get_contest(game.cid)["maintenance_done"]
        play.mark_delivery(game.cid,"pdf","group:111")
        play.mark_delivery(game.cid,"pdf-v2","group:111")
        await mod._maintain_contest(bot,store.get_contest(game.cid),["111"])
    asyncio.run(run())
    texts=[str(call.kwargs["message"]) for call in bot.call_api.call_args_list if call.args[0]=="send_group_msg"]
    assert any("最终榜" in text for text in texts)
    assert any("原题公开" in text for text in texts)
    assert not any("开始封榜" in text or "滚榜" in text for text in texts)
    assert store.get_contest(game.cid)["maintenance_done"]


def test_failed_preparation_has_failure_notice_no_countdowns_and_retry_restores(plugin,game):
    mod,bot=plugin
    with store.connection() as db:
        db.execute("UPDATE contests SET status='failed' WHERE id=?",(game.cid,))
    game.clock[0]=game.spec.start_at-300
    # Use an independently-created earlier timestamp so the five-minute notice is due.
    with store.connection() as db:
        db.execute("UPDATE contests SET created_at=1 WHERE id=?",(game.cid,))
    record=store.get_contest(game.cid)
    assert notices.due_notices(record,game.clock[0])==[]
    asyncio.run(mod._maintain_contest(bot,record,["111"]))
    text=str(bot.call_api.call_args.kwargs["message"])
    assert "没准备好" in text and "还有5分钟" not in text
    store.retry_preparation(game.cid,bot_id="10000")
    store.save_prepared(game.cid,[task(1),task(2)],"test")
    asyncio.run(mod._maintain_contest(bot,store.get_contest(game.cid),["111"]))
    assert any("已准备好" in str(call.kwargs["message"]) for call in bot.call_api.call_args_list)
    assert store.get_contest(game.cid)["preparation_attempt"]==2


@pytest.mark.parametrize("settled",[False,True])
def test_deleted_contest_cancellation_survives_restart_and_is_idempotent(plugin,game,settled):
    mod,bot=plugin
    start(game)
    row=submit(game,101,1,10)
    if settled:
        end(game)
        reveal_all(game)
        board.mark_published(game.cid)
        play.settle_contest(game.cid)
    before=play.account_rating("10000","101")
    record=store.delete_contest(game.cid,bot_id="10000")
    assert record["cancel_notice_pending"]
    assert store.pending_contests("10000")[0]["status"]=="deleted"
    assert not play.submission_text(row["id"])
    async def run():
        await mod._maintain_contest(bot,record,["111"])
        assert not store.pending_contests("10000")
        count=bot.call_api.await_count
        record_again=store.delete_contest(game.cid,bot_id="10000")
        await mod._maintain_contest(bot,record_again,["111"])
        assert bot.call_api.await_count==count
    asyncio.run(run())
    assert store.upcoming_text("10000")=="暂时没有接下来的比赛。"
    with pytest.raises(store.ContestError):
        board.rank_text(game.cid)
    assert play.account_rating("10000","101")==before
    assert play.has_settlement(game.cid)==settled
    texts=[str(call.kwargs["message"]) for call in bot.call_api.call_args_list]
    assert len(texts)==1 and "已取消" in texts[0]
    assert ("Rating保留" if settled else "不再滚榜") in texts[0]



def test_group_timeout_counts_as_failure_and_private_alert_failure_never_blocks(plugin,game,monkeypatch):
    mod,bot=plugin
    async def api(name,**kwargs):
        if name=="send_group_msg":
            await asyncio.Event().wait()
        raise RuntimeError("creator offline")
    bot.call_api.side_effect=api
    monkeypatch.setattr(dispatch,"api_timeout",lambda:.01)
    monkeypatch.setattr(mod,"get_bots",lambda:{"10000":bot})
    monkeypatch.setattr(mod,"_enabled_groups",AsyncMock(return_value=["111"]))
    async def run():
        for number in range(3):
            assert await mod._broadcast(bot,game.record,["111"],"timeout","notice")== (number==2)
            game.clock[0]+=30
        await mod._tick(wait=True)
        for task in list(mod._delivery_alert_jobs.values()):
            await task
        assert not dispatch.pending_alerts("10000")  # Alert has a persisted retry deadline.
        game.clock[0]+=30
        assert len(dispatch.pending_alerts("10000"))==1
        # Publication proceeds with the suspended group even if creator stays offline.
        start(game)
        submit(game,101,1,1)
        end(game)
        for _ in range(3):
            await mod._maintain_contest(bot,store.get_contest(game.cid),["111"])
            game.clock[0]+=5
        assert play.has_settlement(game.cid)
    asyncio.run(run())


def test_cancelled_runs_do_not_inflate_hidden_attempt_count(plugin,game):
    start(game)
    first=submit(game,101,1,49,verdict=None)
    later=submit(game,101,2,50,verdict=None)
    play.finish_submission(first["id"],"ACCEPTED")
    game.clock[0]=game.spec.start_at+55*60
    rows,frozen=board.standings(game.cid)
    assert frozen and rows[0]["cells"][0]["pending"]==1
    assert play.submission_cancelled(later["id"])


def test_old_pdf_replaced_once_before_marking_semantic_version(plugin,game,monkeypatch):
    mod,bot=plugin
    play.mark_delivery(game.cid,"pdf","group:111")
    reference={"group_id":"111","file_id":"legacy-file"}
    monkeypatch.setattr(booklet,"pending_booklet_deletions",lambda record:[reference])
    deletion=AsyncMock()
    upload=AsyncMock()
    monkeypatch.setattr(booklet,"delete_group_booklet",deletion)
    monkeypatch.setattr(booklet,"upload_group_booklet",upload)
    async def run():
        await mod._pdf_to_groups(bot,game.record,["111"])
        await mod._pdf_jobs[game.cid]
        await mod._pdf_to_groups(bot,game.record,["111"])
        assert play.delivery_sent(game.cid,"pdf-v2","group:111")
        await mod._pdf_to_groups(bot,game.record,["111"])
    asyncio.run(run())
    deletion.assert_awaited_once()
    upload.assert_awaited_once()
    assert deletion.call_args.args[2]==reference
    assert upload.call_args.kwargs["contest_id"]==game.cid


def test_rejudge_cancels_snapshot_entries_after_earlier_rejudge_ac(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    submit(game,101,1,2,verdict="UNCERTAIN")
    later=submit(game,101,2,3,verdict="UNCERTAIN")
    end(game)
    monkeypatch.setattr(mod.problems,"judge_submission",AsyncMock(return_value=mod.problems.ContestJudgeResult("ACCEPTED",True)))
    asyncio.run(mod._rejudge(bot,store.get_contest(game.cid)))
    assert mod.problems.judge_submission.await_count==1
    assert play.submission_cancelled(later["id"])
    assert play.ready_for_publication(game.cid)


def test_resume_during_rolling_keeps_cursor_and_does_not_replay_old_events(plugin,game):
    mod,bot=plugin
    start(game)
    submit(game,101,1,50)
    submit(game,102,2,52)
    end(game)
    dispatch.set_skipped(game.cid,"111",bot_id="10000",skip=True)
    first=board.next_roll_event(game.cid)
    assert asyncio.run(mod._broadcast(bot,store.get_contest(game.cid),["111"],"roll:0",first["text"]))
    board.acknowledge_roll_event(game.cid,0)
    dispatch.set_skipped(game.cid,"111",bot_id="10000",skip=False)
    game.clock[0]+=5
    play.mark_delivery(game.cid,"pdf","group:111")
    play.mark_delivery(game.cid,"pdf-v2","group:111")
    asyncio.run(mod._maintain_contest(bot,store.get_contest(game.cid),["111"]))
    with store.connection() as db:
        state=db.execute("SELECT cursor FROM contest_rollouts WHERE contest_id=?",(game.cid,)).fetchone()
        assert state["cursor"]==2
    # Second event is now acknowledged. Its body differs from the event skipped before resume.
    sent=[str(call.kwargs["message"]) for call in bot.call_api.call_args_list if call.args[0]=="send_group_msg"]
    assert not any(first["text"] in text for text in sent)
    assert any("滚榜" in text for text in sent)



def test_caller_cancellation_is_not_swallowed_when_row_was_already_invalidated(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    async def run():
        entered=asyncio.Event()
        async def judge(*args):
            entered.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(mod.problems,"judge_submission",judge)
        parent=asyncio.create_task(mod.try_submit(bot,incoming("",mid=1),"A first"))
        await entered.wait()
        # Invalidate the row and cancel child + caller in the same event-loop turn.
        for mid in [10,11]:
            store.group_submission(game.cid,bot_id="10000",user_id="101",group_id="111",message_id=str(mid),received_at=int(game.clock[0]))
        mod._cancel_judges(game.cid,user_id="101")
        parent.cancel()
        with pytest.raises(asyncio.CancelledError):
            await parent
        await mod.shutdown()
    asyncio.run(run())
    assert verdicts(game.cid)[0]["verdict"]=="CANCELLED"
    assert not any(call.args[0].startswith("send_") for call in bot.call_api.call_args_list)


def test_accepted_contest_tasks_only_enter_solved_counts_after_finalization(game,monkeypatch):
    from bot.services import submission
    record=start(game)
    row=submit(game,101,1,1)
    submit(game,102,2,2,verdict="WRONG_ANSWER")
    assert submission.get_rank_entry_for_user('101') is None
    end(game)
    reveal_all(game)
    board.mark_published(game.cid)
    assert play.settle_contest(game.cid) is not None
    assert submission.get_rank_entry_for_user('101') is None
    play.finalize_settled_contest(game.cid)
    entry=submission.get_rank_entry_for_user('101')
    level=store.ordered_items(record,official=True)[0]['difficulty']
    assert entry['total_solved']==1 and entry['difficulty_solved_counts'][level]==1
    assert submission.get_rank_entry_for_user('102') is None
    # Simulate a crash after the JSON write and before the SQLite acknowledgement.
    with store.connection() as db:
        db.execute('UPDATE contest_settlements SET solved_imported=0 WHERE contest_id=?',(game.cid,))
    play.import_finished_passes('10000')
    assert submission.get_rank_entry_for_user('101')['total_solved']==1
    assert play.submission_text(row['id'])==''


def test_contest_quote_is_rejected_before_registration_or_judging(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game)
    monkeypatch.setattr(mod,'reply_message_id',lambda event:123)
    asyncio.run(mod.try_submit(bot,incoming('',mid=1),'A full solution'))
    with store.connection() as db:
        play._schema(db)
        assert not db.execute('SELECT 1 FROM contest_submissions WHERE contest_id=?',(game.cid,)).fetchone()
    mod.problems.judge_submission.assert_not_awaited()
    assert '不支持引用' in str(bot.call_api.call_args.kwargs['message'])


def test_live_contest_queue_records_letter_and_clears_after_cancellation(plugin,game,monkeypatch):
    from bot.services import judge_queue
    mod,bot=plugin
    start(game)
    monkeypatch.setattr(judge_queue,'_entries',{})
    async def run():
        entered=asyncio.Event()
        async def judge(*args):
            entered.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(mod.problems,'judge_submission',judge)
        task=asyncio.create_task(mod.try_submit(bot,incoming('',mid=1),'A full solution'))
        await entered.wait()
        entries=judge_queue.snapshot('10000')
        assert len(entries)==1 and entries[0].target=='C000001 A'
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        await asyncio.sleep(0)
        assert not judge_queue.snapshot('10000')
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["freeze", "ratings"])
def test_shared_temporary_standings_survive_multi_group_retry(plugin, game, kind):
    mod, bot = plugin
    sent = []
    async def send(api, **params):
        assert api == "send_group_msg"
        image = params["message"][0].data["file"]
        assert image.startswith("base64://")
        sent.append((params["group_id"], image))
        if len(sent) == 2:
            raise OSError("transient failure")
    bot.call_api = send
    async def run():
        async def make_image():
            return await mod.rendering.render_notice(game.cid, kind, "<table/>")
        draw = AsyncMock(side_effect=make_image)
        assert not await mod._broadcast(bot, game.record, ["111","222"], kind, draw)
        assert not await mod._broadcast(bot, game.record, ["111","222"], kind, draw)
        draw.assert_awaited_once()
        assert (game.cid,kind) in mod._pending_tables
        game.clock[0] += 3601
        assert await mod._broadcast(bot, game.record, ["111","222"], kind, draw)
        draw.assert_awaited_once()
        assert not mod._pending_tables
        assert [x[0] for x in sent] == [111,222,222]
        assert len({x[1] for x in sent}) == 1
        assert not list((game.tmp / "boards").rglob("*.png"))
        async def final():
            return await mod.rendering.render_notice(game.cid, "最终榜", "<table>final</table>", keep=True)
        bot.call_api = AsyncMock()
        assert await mod._broadcast(bot, game.record, ["111","222"], "final-rank", final)
        assert len(list((game.tmp / "boards").rglob("*.png"))) == 1
    asyncio.run(run())
