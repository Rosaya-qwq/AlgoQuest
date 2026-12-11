import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import importlib
import json
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import PrivateMessageEvent, GroupMessageEvent, Message
from nonebot.exception import FinishedException

from bot.services import aq_rating as aq
from bot.services import contest_store as store, contest_play as play, contest_problems as pools, contest_board as board
from bot.services.contest_config import ContestSpec, parse_contest_spec, contest_help


def item(key="1A", rating=650, source="cf"):
    return {"uid":source+":"+key,"source":source,"key":key,
            "canonical":("CF" if source=="cf" else "AT_")+key,
            "url":"https://example.test/"+key,"rating":rating,"difficulty":"check-in","ref":{}}


@pytest.fixture
def game(monkeypatch,tmp_path):
    clock=[1000]
    monkeypatch.setattr(store,"CONTEST_DB_PATH",tmp_path/"contests.sqlite3")
    monkeypatch.setattr(aq,"AQ_DB_PATH",tmp_path/"aq.sqlite3")
    monkeypatch.setattr(store.time,"time",lambda: clock[0])
    spec=ContestSpec("蓝毛杯#0",1200,duration=60,penalty=5,difficulty=(1,1,0,0,0))
    record=store.create_contest(spec,bot_id="10000",creator_id="90001")
    record=store.save_prepared(record["id"],[item(),item("1303A",700)],"aq-test")
    return SimpleNamespace(clock=clock,cid=record["id"],record=record,spec=spec)


def start(game,*users):
    for uid in users:
        store.register(game.cid,bot_id="10000",user_id=uid)
    game.clock[0]=1200
    store.start_due_contests(now=1200,rng=random.Random(3))
    return store.get_contest(game.cid)


def submit(game,uid,mid,received,solution="思路",index=1,reply=None,verdict="ACCEPTED"):
    row,problem,text=play.begin_submission(game.cid,index,bot_id="10000",user_id=uid,
        message_id=mid,solution=solution,received_at=received,reply_id=reply)
    if text is not None:
        play.finish_submission(row["id"],verdict)
    return row,problem,text


def test_parse_defaults_hash_spaces_and_reordered_fields(monkeypatch):
    stamp=datetime(2030,1,1,tzinfo=timezone.utc).timestamp()
    spec=parse_contest_spec('times:2030/01/02,20:00 name:"蓝 毛杯#0" difficulty:[1, 1, 1, 1, 1]',now=stamp)
    assert spec.name=="蓝 毛杯#0" and spec.duration==60 and spec.penalty==5
    assert spec.end_at-spec.start_at==3600
    assert datetime.fromtimestamp(spec.start_at,timezone.utc).hour==12
    monkeypatch.setenv("ALGOQUEST_CONTEST_HELP_EXAMPLE","/contest name:蓝毛杯#0 custom-example")
    assert "custom-example" in contest_help()


@pytest.mark.parametrize("extra",[
    "duration:0","penalty:-1","difficulty:[1,1]","difficulty:[true,1,1,1,1]",
    "difficulty:[0,0,0,0,0]","source:cf","name:另一个名字",
])
def test_bad_creation_fields_rejected(extra):
    base="name:蓝毛杯#0 times:2030/01/02,20:00 difficulty:[1,1,1,1,1]"
    if extra.startswith("difficulty:"):
        base="name:蓝毛杯#0 times:2030/01/02,20:00"
    with pytest.raises(ValueError):
        parse_contest_spec(base+" "+extra,now=0)


def test_duplicate_name_atomic_and_delete_allows_new_id(game):
    with pytest.raises(store.ContestError,match="比赛名"):
        store.create_contest(game.spec,bot_id="10000",creator_id="90001")
    store.delete_contest(game.cid,bot_id="10000")
    second=store.create_contest(game.spec,bot_id="10000",creator_id="90001")
    assert second["id"]>game.cid
    with pytest.raises(store.ContestError):
        store.get_contest(game.cid)
    assert store.parse_id(store.contest_id(second["id"]))==second["id"]


def test_admin_sort_edit_stability_and_one_time_official_shuffle(game):
    original=game.record["items"]
    added=store.replace_items(game.cid,[*original,item("arc017_1",680,"at")],bot_id="10000")
    assert added["items"][:2]==original
    assert [p["rating"] for p in store.ordered_items(added)]==[650,680,700]
    assert "1. CF1A" in store.admin_text(added)
    record=start(game,"20000")
    frozen=list(record["official_order"])
    store.start_due_contests(now=1300,rng=random.Random(100))
    assert store.get_contest(game.cid)["official_order"]==frozen
    assert set(frozen)=={p["uid"] for p in added["items"]}
    with pytest.raises(store.ContestError,match="不能修改"):
        store.replace_items(game.cid,original,bot_id="10000")


def test_edit_locked_at_wall_clock_start_even_before_scheduler_runs(game):
    game.clock[0]=1200
    with pytest.raises(store.ContestError):
        store.replace_items(game.cid,[item()],bot_id="10000")


def test_start_notifications_persist_and_deleted_games_do_not_start(game):
    start(game)
    assert len(store.unnotified_started("10000"))==1
    store.mark_start_notified(game.cid)
    assert store.unnotified_started("10000")==[]
    store.delete_contest(game.cid,bot_id="10000")
    assert store.start_due_contests(now=5000)==[]


def test_submission_auto_enrolls_and_deadline_excludes_exact_end(game):
    start(game,"20000")
    submit(game,"20001",1,1300)
    assert store.is_registered(game.cid,"20001")
    with pytest.raises(store.ContestError,match="时间"):
        submit(game,"20000",1,game.spec.end_at)
    row,_,_=submit(game,"20000",1,game.spec.end_at-1)
    assert row["received_at"]==game.spec.end_at-1


def test_contest_quotes_are_disabled_and_duplicate_does_not_rejudge(game):
    start(game,"20000","20001")
    submit(game,"20000",1,1300,"完整做法",verdict="INCOMPLETE")
    for uid in ["20000","20001"]:
        with pytest.raises(store.ContestError,match="不支持引用"):
            submit(game,uid,2,1350,"补充理由",reply=1,verdict="INCOMPLETE")
    row,_,text=submit(game,"20001",3,1400,"自己的完整思路")
    assert text=="自己的完整思路" and row['parent_id'] is None
    _,_,text=submit(game,"20001",3,1400,"重复桥接上报")
    assert text is None


def test_ac_penalty_uses_receipt_time_prior_valid_rejections_and_ignores_unsolved(game):
    record=start(game,"20000")
    submit(game,"20000",1,1300,verdict="WRONG_ANSWER")
    submit(game,"20000",2,1400,verdict="UNCERTAIN")
    submit(game,"20000",3,1500)
    for mid in range(10,110):
        submit(game,"20000",mid,1600+mid,index=2,verdict="INCOMPLETE")
    with store.connection() as db:
        results,uncertain=play._results_for_user(db,record,"20000")
    first_uid=record["official_order"][0]
    second_uid=record["official_order"][1]
    assert results[first_uid].penalty_seconds==300+300
    assert not results[second_uid].accepted and results[second_uid].penalty_seconds is None
    assert uncertain  # An earlier undecided run may change first AC time/penalty.


def test_end_settlement_once_perf_based_and_cleanup_does_not_change_difficulty(game):
    record=start(game,"20000","20001")
    submit(game,"20000",1,1400)
    submit(game,"20001",2,1500,verdict="WRONG_ANSWER")
    game.clock[0]=game.spec.end_at
    store.start_due_contests(now=game.clock[0])
    assert board.next_roll_event(game.cid) is None
    assert board.roll_complete(game.cid)
    board.mark_published(game.cid)
    result=play.settle_contest(game.cid)
    assert all(row['delta']==row['performance_delta']+row['rank_bonus'] for row in result.values())
    assert all(abs(row['rank_bonus'])<=300 for row in result.values())
    assert result["20000"]["delta"]>0>result["20001"]["delta"]
    before={uid:play.account_rating("10000",uid) for uid in result}
    assert play.settle_contest(game.cid)==result
    assert {uid:play.account_rating("10000",uid) for uid in result}==before
    prior=aq.difficulty_ratings()
    play.finalize_settled_contest(game.cid)
    play.finalize_settled_contest(game.cid)
    assert aq.difficulty_ratings()==prior
    assert not aq.AQ_DB_PATH.exists()
    with store.connection() as db:
        assert all(not row["solution"] for row in db.execute("SELECT * FROM contest_submissions"))


def test_uncertain_and_pending_results_block_rating_and_keep_text_for_rejudge(game):
    start(game,"20000")
    row,_,_=submit(game,"20000",1,1400,verdict="UNCERTAIN")
    game.clock[0]=game.spec.end_at
    store.start_due_contests(now=game.clock[0])
    assert play.settle_contest(game.cid) is None
    assert play.submission_text(row["id"])=="思路"
    play.mark_pending(row["id"])
    assert play.settle_contest(game.cid) is None
    play.finish_submission(row["id"],"ACCEPTED")
    assert board.next_roll_event(game.cid) is None
    board.mark_published(game.cid)
    assert play.settle_contest(game.cid) is not None


def test_fixed_aq_mapping_is_monotone_and_configurable(monkeypatch):
    for source in ("cf","at"):
        values=[aq.map_source_rating(source,r) for r in range(-1000,5001,10)]
        assert values==sorted(values) and all(type(v) is int and 0<=v<=5000 for v in values)
    monkeypatch.setenv("AQ_RATING_CF_ANCHORS","[[0,0],[1000,700],[2000,1700]]")
    assert aq.map_source_rating("cf",1500)==1200
    assert aq.map_source_rating("cf",1500)==aq.map_source_rating("cf",1500)
    monkeypatch.setenv("AQ_RATING_CF_ANCHORS","[[0,0],[1000,700],[2000,600]]")
    with pytest.raises(ValueError):
        aq.map_source_rating("cf",1500)


def event(text,user=90001,group=False):
    payload=dict(time=1,self_id=10000,post_type="message",message_type="group" if group else "private",
        sub_type="normal" if group else "friend",user_id=user,message_id=123,
        message=Message(text),raw_message=text,font=0,sender={"user_id":user,"nickname":"Alice"})
    if group:
        payload["group_id"]=30000
    return (GroupMessageEvent if group else PrivateMessageEvent)(**payload)


@pytest.fixture
def plugin(monkeypatch,game,tmp_path):
    from bot.services import group_config
    monkeypatch.setattr(group_config,"GROUP_CONFIG_PATH",tmp_path/"groups.json")
    try:
        driver=nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi",log_level="WARNING")
        driver=nonebot.get_driver()
    monkeypatch.setattr(driver.config,"superusers",{"90001"})
    mod=importlib.import_module("bot.plugins.contest")
    monkeypatch.setattr(mod,"_jobs",{})
    monkeypatch.setattr(mod,"_runtime_jobs",{})
    monkeypatch.setattr(mod,"_pdf_jobs",{})
    monkeypatch.setattr(mod,"_pdf_delivery_jobs",{})
    monkeypatch.setattr(mod,"_retry_after",{})
    monkeypatch.setattr(mod,"_group_cache",{})
    monkeypatch.setattr(mod,"_user_locks",{})
    for name in ("_judge_jobs","_judge_rows","_delivery_alert_jobs","_name_cache"):
        monkeypatch.setattr(mod,name,{})
    client=SimpleNamespace(self_id="10000",call_api=AsyncMock(),send=AsyncMock())
    async def finish(message=None):
        raise FinishedException
    monkeypatch.setattr(mod.contest_cmd,"finish",finish)
    from bot.services import contest_render
    monkeypatch.setattr(contest_render,"BOARD_DIR",tmp_path/"boards")
    async def draw(document,path,**kwargs):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(b"mock-png")
    monkeypatch.setattr(contest_render,"render_html_to_png",draw)
    return mod,client


async def invoke(mod,bot,message,text):
    with pytest.raises(FinishedException):
        await mod.handle_contest(bot,message,Message(text))


@pytest.mark.parametrize("text",["help","join C000001",
    "name:比赛 times:2030/01/01,20:00 difficulty:[1,1,1,1,1]","del C000001"])
def test_group_messages_never_trigger_contest_apis(plugin,text):
    mod,bot=plugin
    asyncio.run(invoke(mod,bot,event(text,group=True),text))
    assert not any(call.args[0].startswith("send_") for call in bot.call_api.call_args_list)


def test_non_admin_cannot_create_or_delete(plugin):
    mod,bot=plugin
    asyncio.run(invoke(mod,bot,event("del C000001",user=20000),"del C000001"))
    assert not any(call.args[0].startswith("send_") for call in bot.call_api.call_args_list)


def test_private_contest_submit_only_sends_final_verdict(plugin,game,monkeypatch):
    mod,bot=plugin
    start(game,"20000")
    judge=AsyncMock(return_value=pools.ContestJudgeResult("INCOMPLETE",False))
    monkeypatch.setattr(pools,"judge_submission",judge)
    asyncio.run(invoke(mod,bot,event("submit C000001 1 思路",user=20000),"submit C000001 1 思路"))
    assert judge.await_count==1
    assert sum(call.args[0]=="send_private_msg" for call in bot.call_api.call_args_list)==1
    call=bot.call_api.call_args
    assert call.kwargs["user_id"]==20000 and str(call.kwargs["message"])=="未通过"


def test_admin_view_is_sorted_plain_text_and_start_reissues_formal_order(plugin,game,monkeypatch):
    mod,bot=plugin
    asyncio.run(invoke(mod,bot,event("C000001"),"C000001"))
    assert all(segment.type=="text" for segment in bot.call_api.call_args.kwargs["message"])
    assert "管理员题单" in str(bot.call_api.call_args.kwargs["message"])
    start(game)
    monkeypatch.setattr(mod,"get_bots",lambda:{"10000":bot})
    asyncio.run(mod._tick(wait=True))
    assert "正式题目顺序" in str(bot.call_api.call_args.kwargs["message"])
    before=bot.call_api.await_count
    asyncio.run(mod._tick(wait=True))
    assert bot.call_api.await_count==before


def test_contest_judging_discards_secret_hints(monkeypatch):
    from bot.services import submission
    problem=SimpleNamespace(statement_text="题面",tutorial_text="",tutorial_url="")
    monkeypatch.setattr(pools,"prepare_problem",AsyncMock(return_value=problem))
    review=SimpleNamespace(verdict="INCOMPLETE",accepted=False,safe_feedback=["秘密提示"])
    judge=AsyncMock(return_value=review)
    monkeypatch.setattr(submission,"review_submission",judge)
    result=asyncio.run(pools.judge_submission(1,{"difficulty":"easy"},"思路"))
    assert result.message=="未通过" and not hasattr(result,"safe_feedback")
    assert judge.call_args.kwargs["profile"]=="contest"


def test_private_temporary_session_group_context_is_preserved(plugin):
    mod,bot=plugin
    incoming=event("help",user=20000)
    incoming.sender.group_id=30000
    asyncio.run(invoke(mod,bot,incoming,"help"))
    call=bot.call_api.call_args
    assert call.args==("send_private_msg",)
    assert call.kwargs["group_id"]==30000 and call.kwargs["user_id"]==20000


def test_private_admin_creation_is_async_and_reply_has_sorted_text(plugin,game,monkeypatch):
    mod,bot=plugin
    monkeypatch.setattr(pools,"select_problems",AsyncMock(return_value=[item("x",1300),item("y",650)]))
    monkeypatch.setattr(pools,"prepare_problem",AsyncMock())
    text="times:2030/01/02,20:00 name:新比赛 difficulty:[1,1,0,0,0]"
    async def run():
        await invoke(mod,bot,event(text),text)
        pending=list(mod._jobs.values())
        assert pending
        await asyncio.gather(*pending)
    asyncio.run(run())
    assert bot.call_api.await_count==2
    assert "已建立" in str(bot.call_api.call_args_list[0].kwargs["message"])
    assert "1. CFy" in str(bot.call_api.call_args.kwargs["message"])
    assert all(segment.type=="text" for segment in bot.call_api.call_args.kwargs["message"])


def test_mixed_selection_uses_aq_scores_instead_of_source_ratings(monkeypatch):
    from bot.services.problem_random import ProblemRef
    refs={
        "cf":[ProblemRef(999,"A","CF题",3500,[])],
        "at":[ProblemRef(0,"abc999_a","AT题",-1000,[],"at","abc999_a","abc999")],
    }
    monkeypatch.setattr(pools,"catalogs",AsyncMock(return_value=refs))
    monkeypatch.setattr(pools,"difficulty_ratings",lambda:{("cf","999A"):700,("at","abc999_a"):800})
    spec=ContestSpec("混选",2000,difficulty=(2,0,0,0,0))
    selected=asyncio.run(pools.select_problems(spec,rng=random.Random(3)))
    assert {item["source"] for item in selected}=={"cf","at"}
    assert [item["rating"] for item in selected]==[700,800]


def test_practice_accept_and_giveup_restore_aq_difficulty_message():
    from bot.services.submission import SubmissionReview, SubmissionUpdate, format_review_message
    problem=SimpleNamespace(source="cf",key="999A",rating=2650,source_rating=2800,url="https://example.test",original_name="题")
    review=SubmissionReview("ACCEPTED",1,1,"",[],"","",[],[],"")
    result=format_review_message(difficulty_key="hard",problem=problem,review=review,
        submission_update=SubmissionUpdate(1,1,1,1))
    assert result.startswith("过了，这题cf rating 2800，AQ rating 2650。")
    plugin=importlib.import_module("bot.plugins.problem_random")
    problem.contest_id=999
    problem.index="A"
    assert plugin._format_giveup_message(problem).startswith("放弃了，这题cf rating 2800，AQ rating 2650。")


@pytest.mark.parametrize("source,native",[("cf",2800),("at",-50)])
def test_dual_rating_text_preserves_source_scale(source,native):
    from bot.services.problem_random import format_problem_ratings
    problem=SimpleNamespace(source=source,key="fixture",rating=1700,source_rating=native)
    assert format_problem_ratings(problem)==f"{source} rating {native}，AQ rating 1700"


def test_source_rating_unavailable_never_substitutes_aq(monkeypatch):
    from bot.services import problem_random as problems
    monkeypatch.setattr(problems,"cached_source_rating",lambda source,key:None)
    problem=SimpleNamespace(source="cf",key="fixture",rating=1700)
    assert problems.format_problem_ratings(problem)=="cf rating 暂无，AQ rating 1700"


def test_aq_pool_preserves_native_score_and_catalog_accepts_unrated(monkeypatch):
    from bot.services import problem_random as problems
    monkeypatch.setattr(problems,"_load_problemset_cache",lambda:{"problems":[
        {"contestId":999,"index":"A","name":"native high","rating":2800},
        {"contestId":999,"index":"B","name":"unrated"},
    ]})
    monkeypatch.setattr(aq,"difficulty_ratings",lambda:{("cf","999A"):700,("cf","999B"):800})
    refs=asyncio.run(problems._load_problem_pool(problems.DIFFICULTIES["check-in"],prefer_cache=True))
    assert [(r.rating,r.source_rating) for r in refs]==[(700,2800),(800,None)]
    catalog=asyncio.run(problems.load_problem_catalog("cf"))
    assert len(catalog)==2 and catalog[1].source_rating is None


def test_cached_catalog_creation_has_all_five_aq_bands_and_old_at_alias(monkeypatch):
    from bot.services import problem_random as problems
    cf={"problems":[{"contestId":999,"index":chr(65+i),"name":"fixture","rating":rating}
        for i,rating in enumerate([800,1400,2000,2700,3400])]}
    atkeys=[seed["key"] for seed in aq._seeds()["problems"] if seed["source"]=="at"]
    at={"problems":{key:{"contest_id":key.rsplit("_",1)[0],"title":"fixture"} for key in atkeys},
        "models":{key:{"difficulty":-100} for key in atkeys}}
    monkeypatch.setattr(problems,"_load_problemset_cache",lambda:cf)
    monkeypatch.setattr(problems,"_load_atcoder_cache",lambda:at)
    spec=ContestSpec("fixture",2000,difficulty=(1,1,1,1,1))
    selected=asyncio.run(pools.select_problems(spec,rng=random.Random(3)))
    assert len(selected)==5
    assert len({p["difficulty"] for p in selected})==5
    assert all(problems.DIFFICULTIES[p["difficulty"]].contains(p["rating"]) for p in selected)
    resolved=asyncio.run(pools.resolve_problem("ARC_001B"))
    assert resolved["key"]=="arc001_2" and resolved["rating"]==aq.map_source_rating("at",-100)
    assert resolved["ref"]["source_rating"]==-100



def test_admin_can_list_ended_contests_and_bulk_reset_but_regular_users_cannot(plugin,game,monkeypatch):
    from bot.services import submission
    mod,bot=plugin
    monkeypatch.setattr(submission,"_load_stats",lambda:{"users":{"20000":{},"20001":{}}})
    play.set_account_rating("10000","20000",1800,actor_id="90001")
    start(game)
    game.clock[0]=game.spec.end_at
    store.start_due_contests()
    asyncio.run(invoke(mod,bot,event("list all"),"list all"))
    assert "已结束" in str(bot.call_api.call_args.kwargs["message"])
    with pytest.raises(FinishedException):
        asyncio.run(mod.handle_set(bot,event("rating all 1700"),Message("rating all 1700")))
    assert play.account_ratings("10000")=={"20000":1700,"20001":1700}
    before=bot.call_api.await_count
    asyncio.run(invoke(mod,bot,event("list all",user=20000),"list all"))
    with pytest.raises(FinishedException):
        asyncio.run(mod.handle_set(bot,event("rating all 0",user=20000),Message("rating all 0")))
    assert bot.call_api.await_count==before
    assert play.account_rating("10000","20000")==1700
