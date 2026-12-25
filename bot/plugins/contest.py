"""Contest commands, private judging and persistent public contest lifecycle."""
from __future__ import annotations
from bot.services.commands import command_aliases

import asyncio
import inspect
import json
from contextlib import suppress
from pathlib import Path
import re
import time

from nonebot import get_bots,get_driver,on_command
from nonebot.adapters.onebot.v11 import Bot,Message,MessageEvent,MessageSegment,PrivateMessageEvent,GroupMessageEvent
from nonebot.exception import FinishedException
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.plugin import PluginMetadata

from bot.services import contest_store as store,contest_play as play,contest_problems as problems
from bot.services import contest_board as board,contest_booklet as booklet,contest_notices as notices
from bot.services import contest_render as rendering
from bot.services import contest_delivery as dispatch
from bot.services.contest_config import contest_help,parse_contest_spec,problem_index,problem_label,format_time
from bot.services.aq_rating import SCALE_VERSION
from bot.services.group_config import algo_enabled_for_event,algo_group_ids
from bot.services.message_refs import reply_message_id
from bot.services.permissions import is_superuser

__plugin_meta__=PluginMetadata(name="比赛",description="私聊交思路，群内看ACM榜和比赛通知。",usage="/contest help")
contest_cmd=on_command("contest", aliases=command_aliases('contest'),priority=4,block=True)
rating_cmd=on_command("rating", aliases=command_aliases('rating'),priority=4,block=True)
set_cmd=on_command("set", aliases=command_aliases('set'),priority=4,block=True)
_jobs: dict[int,asyncio.Task]={}
_runtime_jobs: dict[int,asyncio.Task]={}
_pdf_jobs: dict[int,asyncio.Task]={}
_pdf_delivery_jobs: dict[int,asyncio.Task]={}
_judge_jobs: dict[int,asyncio.Task]={}
_judge_rows: dict[int,dict]={}
_delivery_alert_jobs: dict[tuple,asyncio.Task]={}
_user_locks: dict[tuple[int,str],asyncio.Lock]={}
_runtime_task: asyncio.Task|None=None
_retry_after: dict[tuple,float]={}
_group_cache: dict[str,tuple[float,set[str]]]={}
_name_cache: dict[int,tuple[float,tuple[str,...],dict[str,str]]]={}
_pending_tables: dict[tuple[int,str],Message]={}


def _chunks(text: str,limit: int=1600):
    current=""
    for line in text.splitlines(keepends=True):
        while len(line)>limit:
            if current:
                yield current
                current=""
            yield line[:limit]
            line=line[limit:]
        if len(current)+len(line)>limit:
            yield current
            current=""
        current+=line
    if current:
        yield current


async def _private_text(bot: Bot,user_id: str,text: str):
    route=store.private_group(str(bot.self_id),str(user_id))
    for part in _chunks(text):
        await bot.call_api("send_private_msg",user_id=int(user_id),message=Message(MessageSegment.text(part)),
                           **({"group_id":route} if route is not None else {}))


def _notice_message(notice):
    segment=MessageSegment.image(notice.png if notice.png is not None else notice.path.resolve().as_uri())
    segment.data["summary"]=notice.summary
    return Message(segment)


async def _private_notice(bot,user_id,notice):
    route=store.private_group(str(bot.self_id),str(user_id))
    await bot.call_api("send_private_msg",user_id=int(user_id),message=_notice_message(notice),
        **({"group_id":route} if route is not None else {}))


async def _event_notice(bot,event,notice):
    if isinstance(event,PrivateMessageEvent):
        await _private_notice(bot,str(event.user_id),notice)
    else:
        await bot.send(event,_notice_message(notice))


async def _contest_names(bot,cid):
    from bot.services.user_names import resolve_user_names
    with store.connection() as db:
        uids=[row["user_id"] for row in play.entry_rows(db,cid)]
    cached=_name_cache.get(cid)
    if cached and cached[0]>time.monotonic() and cached[1]==tuple(uids):
        return cached[2]
    names=await resolve_user_names(bot,uids)
    _name_cache[cid]=(time.monotonic()+60,tuple(uids),names)
    with store.connection() as db:
        for uid,name in names.items():
            db.execute("INSERT OR REPLACE INTO contest_display_names VALUES(?,?,?)",(cid,uid,name))
    return names


async def _event_text(bot,event,text):
    if isinstance(event,PrivateMessageEvent):
        await _private_text(bot,str(event.user_id),text)
    else:
        for part in _chunks(text):
            await bot.send(event,Message(MessageSegment.text(part)))


def _remember_route(bot,event):
    if isinstance(event,PrivateMessageEvent):
        hint=getattr(event,"group_id",None) or getattr(event.sender,"group_id",None)
        store.remember_private_route(str(bot.self_id),str(event.user_id),hint)


def _track(cid: int,coroutine,*,bucket=None):
    bucket=_jobs if bucket is None else bucket
    task=asyncio.create_task(coroutine)
    bucket[cid]=task
    def done(completed):
        if bucket.get(cid) is completed:
            bucket.pop(cid,None)
        if not completed.cancelled() and completed.exception():
            logger.warning(f"Contest background task failed ({type(completed.exception()).__name__})")
    task.add_done_callback(done)
    return task


async def _enabled_groups(bot) -> list[str]:
    configured=set(algo_group_ids())
    if not configured:
        return []
    bid=str(bot.self_id)
    cached=_group_cache.get(bid)
    if cached is None or cached[0]<=time.monotonic():
        try:
            entries=await asyncio.wait_for(bot.call_api("get_group_list"),timeout=5)
            if not isinstance(entries,list):
                raise ValueError("Invalid group list")
            joined={str(row["group_id"]) for row in entries if isinstance(row,dict) and row.get("group_id")}
            cached=(time.monotonic()+60,joined)
            _group_cache[bid]=cached
        except Exception:
            # Keep the last membership set when the bridge is briefly unavailable.
            if cached is None:
                return sorted(configured,key=int)
    return sorted(configured & cached[1],key=int)


async def _broadcast(bot,record,groups,kind,text) -> bool:
    cid=record["id"]
    groups=[str(gid) for gid in groups if not play.delivery_sent(cid,kind,"group:"+str(gid))
            and dispatch.status(cid,str(gid))!="skipped"]
    key=(cid,kind)
    if not groups:
        _pending_tables.pop(key,None)
        return True
    if all(dispatch.status(cid,gid)=="waiting" for gid in groups):
        return False
    if key in _pending_tables:
        parts=[_pending_tables[key]]
    else:
        if callable(text):
            text=text()
        if inspect.isawaitable(text):
            text=await text
        if isinstance(text,rendering.ImageNotice):
            # Keep one encoded reply across partial retries. A restart can still
            # reconstruct it from the frozen HTML without a temporary PNG cache.
            payload={"summary":text.summary,"document":text.document,"width":text.width}
            frozen=json.loads(play.public_message(cid,"image:"+kind,json.dumps(payload)))
            if frozen["document"]!=text.document or frozen["width"]!=text.width:
                text=await rendering.render_notice(cid,frozen["summary"],frozen["document"],
                                                   width=frozen["width"],keep=kind=="final-rank")
            parts=[_notice_message(text)]
        else:
            text=play.public_message(cid,kind,text)
            parts=list(_chunks(text))
    complete=True
    for gid in groups:
        target="group:"+gid
        if dispatch.status(cid,gid)=="waiting":
            complete=False
            continue
        try:
            store.get_contest(cid,include_deleted=kind=="notice:cancelled")
            for i,part in enumerate(parts):
                chunk_kind=f"{kind}:part:{i}"
                if play.delivery_sent(cid,chunk_kind,target):
                    continue
                await asyncio.wait_for(bot.call_api("send_group_msg",group_id=int(gid),
                    message=part if isinstance(part,Message) else Message(MessageSegment.text(part))),timeout=dispatch.api_timeout())
                play.mark_delivery(cid,chunk_kind,target)
            play.mark_delivery(cid,kind,target)
            dispatch.success(cid,gid)
        except store.ContestError:
            return False
        except Exception as exc:
            logger.warning(f"Contest group delivery failed ({type(exc).__name__})")
            if not dispatch.failure(cid,gid):
                complete=False
    if complete:
        _pending_tables.pop(key,None)
    elif kind in {"freeze","ratings"} and isinstance(parts[0],Message):
        _pending_tables[key]=parts[0]
    return complete


async def _delivery_alert(bot,row):
    cid,gid,channel=row["contest_id"],row["group_id"],row["channel"]
    sent=False
    try:
        label={"text":"文字通知","pdf":"PDF上传","delete-pdf":"PDF删除"}.get(channel,channel)
        reference=f"R{cid}" if store.get_contest(cid,include_deleted=True)["status"]=="deleted" else store.contest_code(cid)
        await asyncio.wait_for(_private_text(bot,row["creator_id"],
            f"{store.contest_code(cid)} 给群 {gid} 的{label}连续失败，已暂停这一项重试，其他群照常。"
            f"\n检查好权限后可用 /contest resume-group {reference} {gid} 恢复。"),
            timeout=dispatch.api_timeout())
        sent=True
    except Exception as exc:
        logger.warning(f"Contest delivery alert failed ({type(exc).__name__})")
    finally:
        dispatch.alert_result(cid,gid,channel,sent=sent)


async def _prepare(bot: Bot,record):
    cid=record["id"]
    try:
        async def assemble():
            items=await problems.select_problems(record["spec"])
            for item in items:
                await problems.prepare_problem(cid,item)
            return items
        items=await asyncio.wait_for(assemble(),timeout=max(1,min(1800,record["start_at"]-time.time())))
        updated=store.save_prepared(cid,items,SCALE_VERSION)
    except asyncio.CancelledError:
        store.preparation_failed(cid)
        raise
    except Exception as exc:
        store.preparation_failed(cid)
        logger.warning(f"Contest preparation failed ({type(exc).__name__})")
        try:
            store.get_contest(cid)
        except store.ContestError:
            return
        await _private_text(bot,record["creator_id"],f"{store.contest_code(cid)} 没准备好，ID留着了，发 /contest retry {store.contest_code(cid)} 重试。")
        return
    try:
        await _private_text(bot,record["creator_id"],store.admin_text(updated))
    except Exception as exc:
        logger.warning(f"Contest prepared admin list unavailable ({type(exc).__name__})")


def _cancel_judges(cid: int,*,user_id: str|None=None,ids=None):
    selected=None if ids is None else set(ids)
    for sid,row in list(_judge_rows.items()):
        if row["contest_id"]!=cid or (user_id is not None and row["user_id"]!=str(user_id)):
            continue
        task=_judge_jobs.get(sid)
        if task and task is not asyncio.current_task() and (selected is None or sid in selected):
            task.cancel()


async def _run_judge(row,item,text):
    from bot.services import judge_queue
    record=store.get_contest(row['contest_id'],include_deleted=True)
    index=next(i for i,value in enumerate(store.ordered_items(record,official=True),1) if value['uid']==item['uid'])
    token=judge_queue.enter(record['bot_id'],row['user_id'],f"{store.contest_id(record)} {problem_label(index)}")
    sid=row["id"]
    outcome=asyncio.get_running_loop().create_future()
    async def perform():
        with judge_queue.bind(token):
            return await _judge(row,item,text)
    task=asyncio.create_task(perform())
    _judge_jobs[sid]=task
    _judge_rows[sid]=row
    def done(completed):
        judge_queue.leave(token)
        if _judge_jobs.get(sid) is completed:
            _judge_jobs.pop(sid,None)
            _judge_rows.pop(sid,None)
        if completed.cancelled():
            if not outcome.done():
                # Deliberate invalidation finishes the waiter silently. Caller
                # cancellation instead cancels outcome, and always propagates.
                try:
                    invalid=play.submission_cancelled(sid)
                except Exception as exc:
                    outcome.set_exception(exc)
                else:
                    if invalid:
                        outcome.set_result(None)
                    else:
                        outcome.cancel()
        else:
            error=completed.exception()
            if not outcome.done():
                if error is not None:
                    outcome.set_exception(error)
                else:
                    outcome.set_result(completed.result())
    task.add_done_callback(done)
    try:
        return await outcome
    except asyncio.CancelledError:
        task.cancel()
        raise


async def _judge(row,item,text):
    try:
        async with _user_locks.setdefault((row["contest_id"],row["user_id"]),asyncio.Lock()):
            from bot.services.judge_queue import mark_current
            mark_current('准备判题')
            if not play.submission_can_judge(row["id"]):
                return None
            try:
                result=await problems.judge_submission(row["contest_id"],item,text)
            except Exception as exc:
                logger.warning(f"Contest judge failed ({type(exc).__name__})")
                result=problems.ContestJudgeResult("UNCERTAIN",False)
            completion=play.finish_submission(row["id"],result.verdict)
            if not completion.applied:
                return None
            _cancel_judges(row["contest_id"],ids=completion.cancelled_ids)
            return result
    except asyncio.CancelledError:
        play.finish_submission(row["id"],"UNCERTAIN")
        raise


def _looks_id(value: str) -> bool:
    return re.fullmatch(r"[Cc]?\d+",value) is not None


def _contest_command(text: str) -> bool:
    first=text.split(maxsplit=1)[0] if text.strip() else ""
    return _looks_id(first) or re.fullmatch(r"[A-Za-z]",first) is not None


def _resolve_args(bot_id: str,text: str,*,received_at: int|None=None):
    parts=text.split(maxsplit=2)
    if not parts:
        raise store.ContestError("私聊 /submit A 思路 交题，/current A 看题。")
    if _looks_id(parts[0]):
        if len(parts)<2:
            raise store.ContestError("私聊 /submit 比赛ID A 思路，或当前比赛直接 /submit A 思路。")
        store.start_due_contests(now=received_at)
        record=store.get_contest(store.resolve_id(parts[0],bot_id=bot_id),bot_id=bot_id)
        label=parts[1]
        body=parts[2] if len(parts)>2 else ""
    else:
        record=store.active_contest(bot_id,now=received_at)
        label=parts[0]
        body=text.split(maxsplit=1)[1] if len(text.split(maxsplit=1))>1 else ""
    index=problem_index(label)
    if not record["official_order"]:
        raise store.ContestError("还没开赛。")
    play._problem(record,index)
    return record,index,body


async def try_submit(bot,event,text: str) -> bool:
    if not _contest_command(text):
        return False
    received=int(time.time())
    _remember_route(bot,event)
    try:
        record,index,solution=_resolve_args(str(bot.self_id),text,received_at=received)
        cid=record["id"]
        if record["status"]!="running" or not record["start_at"]<=received<record["end_at"]:
            raise store.ContestError("现在不在这场比赛的提交时间内。")
        if isinstance(event,GroupMessageEvent):
            count,inserted=store.group_submission(cid,bot_id=str(bot.self_id),user_id=str(event.user_id),
                group_id=str(event.group_id),message_id=str(event.message_id),received_at=received)
            if count>=2:
                _cancel_judges(cid,user_id=str(event.user_id))
            if inserted:
                warning=(f" 疑似公开提交，本场第1次提醒。请私聊 /submit {problem_label(index)} 思路，再在群里交会DQ。" if count==1 else
                         " 本场已达到2次群内提交提醒，已DQ，移出本场榜单和Rating结算。")
                await bot.call_api("send_group_msg",group_id=event.group_id,
                    message=Message(MessageSegment.at(event.user_id))+MessageSegment.text(warning))
            return True
        if not isinstance(event,PrivateMessageEvent):
            return True
        if reply_message_id(event) is not None:
            raise store.ContestError('比赛不支持引用提交，把完整思路写在这次 /submit 后面。')
        if not solution.strip():
            raise store.ContestError('私聊 /submit A 完整解题思路 提交，比赛不支持引用补充。')
        from bot.services.user_names import remember_user_name
        name=getattr(event.sender,"nickname",None) or str(event.user_id)
        remember_user_name(str(bot.self_id),str(event.user_id),name)
        row,item,combined=play.begin_submission(cid,index,bot_id=str(bot.self_id),user_id=str(event.user_id),
            message_id=event.message_id,solution=solution,received_at=received,display_name=name)
        if combined is None:
            if row["verdict"] not in {"PENDING","CANCELLED"}:
                result=problems.ContestJudgeResult(row["verdict"],row["verdict"]=="ACCEPTED")
                await _private_text(bot,str(event.user_id),result.message)
            return True
        result=await _run_judge(row,item,combined)
        if result is None:
            return True
        # A DQ/deletion while the model was running must not produce a new AC reply.
        play.participant_contest(cid,bot_id=str(bot.self_id),user_id=str(event.user_id))
        await _private_text(bot,str(event.user_id),result.message)
    except (ValueError,store.ContestError) as exc:
        await _event_text(bot,event,str(exc))
    except Exception as exc:
        logger.warning(f"Contest submission failed ({type(exc).__name__})")
        await _event_text(bot,event,"暂未判定")
    return True


async def try_cur(bot,event,text: str) -> bool:
    if not _contest_command(text):
        return False
    _remember_route(bot,event)
    try:
        if not isinstance(event,PrivateMessageEvent):
            await _event_text(bot,event,"比赛看题请私聊 /current A，整合PDF在群文件 contest 文件夹。")
            return True
        record,index,extra=_resolve_args(str(bot.self_id),text)
        if extra.strip():
            raise store.ContestError("看题用 /current A，或 /current 比赛ID A。")
        play.participant_contest(record["id"],bot_id=str(bot.self_id),user_id=str(event.user_id))
        rendered=await problems.render_problem(record["id"],play._problem(record,index))
        route=store.private_group(str(bot.self_id),str(event.user_id))
        await bot.call_api("send_private_msg",user_id=event.user_id,
            message=Message(MessageSegment.image(Path(rendered.statement_image).resolve().as_uri())),
            **({"group_id":route} if route is not None else {}))
    except (ValueError,store.ContestError) as exc:
        await _event_text(bot,event,str(exc))
    except Exception as exc:
        logger.warning(f"Contest statement unavailable ({type(exc).__name__})")
        await _event_text(bot,event,"题面暂时没发出来，稍后再试一下，或从群文件取整合PDF。")
    return True


async def try_rank(bot,event,text: str) -> bool:
    if not text.strip():
        return False
    if not isinstance(event,PrivateMessageEvent) and not (is_superuser(event) or algo_enabled_for_event(event)):
        return True
    _remember_route(bot,event)
    try:
        cid=store.resolve_id(text.strip(),bot_id=str(bot.self_id))
        names=await _contest_names(bot,cid)
        reveal_frozen=isinstance(event,PrivateMessageEvent) and is_superuser(event)
        notice=await rendering.render_standings(cid,bot_id=str(bot.self_id),names=names,reveal_frozen=reveal_frozen)
        store.get_contest(cid)
        await _event_notice(bot,event,notice)
    except (ValueError,store.ContestError) as exc:
        await _event_text(bot,event,str(exc))
    return True


async def _rejudge(bot,record):
    cid=record["id"]
    with store.connection() as db:
        if board.is_published(db,cid):
            raise store.ContestError("已经公开结算，不能再改判。")
    by_uid={item["uid"]:item for item in record["items"]}
    for row in play.unresolved_submissions(cid):
        if play.submission_cancelled(row["id"]):
            continue
        text=play.submission_text(row["id"])
        play.mark_pending(row["id"])
        await _run_judge(row,by_uid[row["problem_uid"]],text)
    await _private_text(bot,record["creator_id"],f"{store.contest_code(cid)} 未确定的提交已重判，能结算后会自动滚榜。")


@contest_cmd.handle()
async def handle_contest(bot: Bot,event: MessageEvent,args: Message=CommandArg()):
    _remember_route(bot,event)
    text=args.extract_plain_text().strip()
    parts=text.split()
    if text.lower() in {"list","list all"}:
        if text.lower()=="list all" and not is_superuser(event):
            await contest_cmd.finish()
        if isinstance(event,PrivateMessageEvent) or is_superuser(event) or algo_enabled_for_event(event):
            await _event_text(bot,event,store.upcoming_text(str(bot.self_id),include_ended=text.lower()=="list all"))
        await contest_cmd.finish()
    # Retain earlier /contest submit/problem syntax, including numeric indices.
    if parts and parts[0].lower() in {"submit","problem"} and len(parts)>=3:
        try:
            label=problem_label(int(parts[2])) if parts[2].isdecimal() else parts[2]
        except ValueError as exc:
            await _event_text(bot,event,str(exc))
            await contest_cmd.finish()
        body=text.split(maxsplit=3)[3] if len(text.split(maxsplit=3))>3 else ""
        command=f"{parts[1]} {label}"+(" "+body if body else "")
        if parts[0].lower()=="submit":
            await try_submit(bot,event,command)
        else:
            await try_cur(bot,event,command)
        await contest_cmd.finish()
    if not isinstance(event,PrivateMessageEvent):
        await contest_cmd.finish()
    uid=str(event.user_id)
    admin=is_superuser(event)
    try:
        if not text or text.lower()=="help":
            answer=contest_help() if admin else (
                "/contest list 看赛程\n/current A 私聊看当前比赛题目\n/submit A 思路 私聊提交，提交即参赛\n"
                "/ranklist 比赛ID 看榜\n/rating 看自己的AQ Rating\n比赛中只返回最终判定，不给提示。")
            await _private_text(bot,uid,answer)
        elif parts[0].lower()=="join" and len(parts)==2:
            record=store.get_contest(store.resolve_id(parts[1],bot_id=str(bot.self_id)),bot_id=str(bot.self_id))
            await _private_text(bot,uid,f"{record['spec'].name} 不用提前报名，开赛后私聊 /submit A 思路，有提交就算参赛。")
        elif parts[0].lower() in {"del","delete"} and len(parts)==2:
            if not admin:
                await contest_cmd.finish()
            cid=store.deletion_target(parts[1],bot_id=str(bot.self_id),user_id=str(event.user_id),message_id=str(event.message_id))
            store.delete_contest(cid,bot_id=str(bot.self_id))
            _name_cache.pop(cid,None)
            _cancel_judges(cid)
            for bucket in (_jobs,_runtime_jobs,_pdf_jobs,_pdf_delivery_jobs):
                if task:=bucket.pop(cid,None):
                    task.cancel()
            for key in list(_user_locks):
                if key[0]==cid:
                    _user_locks.pop(key,None)
            for key in list(_retry_after):
                if key[0]==cid:
                    _retry_after.pop(key,None)
            await _private_text(bot,uid,f"{store.contest_code(cid)} 删掉了，会给启用algo的群发取消通知。已结算的Rating保留。")
        elif parts[0].lower() in {"skip-group","resume-group"} and len(parts)==3:
            if not admin:
                await contest_cmd.finish()
            cid=store.resolve_id(parts[1],bot_id=str(bot.self_id),include_deleted=parts[0].lower() in {"del","delete","skip-group","resume-group"})
            skip=parts[0].lower()=="skip-group"
            dispatch.set_skipped(cid,parts[2],bot_id=str(bot.self_id),skip=skip)
            await _private_text(bot,uid,f"{store.contest_code(cid)} 群 {parts[2]} 的发送已{'暂停' if skip else '恢复'}，不影响参赛资格。")
        elif parts[0].lower() in {"retry","rejudge"} and len(parts)==2:
            if not admin:
                await contest_cmd.finish()
            cid=store.resolve_id(parts[1],bot_id=str(bot.self_id),include_deleted=parts[0].lower() in {"del","delete","skip-group","resume-group"})
            if cid in _jobs:
                raise store.ContestError("这场比赛已经有准备或重判任务在跑了。")
            if parts[0].lower()=="retry":
                record=store.retry_preparation(cid,bot_id=str(bot.self_id))
                _track(cid,_prepare(bot,record))
            else:
                record=store.get_contest(cid,bot_id=str(bot.self_id))
                if record["status"]!="ended":
                    raise store.ContestError("比赛结束后才能重判未确定提交。")
                with store.connection() as db:
                    if board.is_published(db,cid):
                        raise store.ContestError("已公开结算，不能再改判。")
                _track(cid,_rejudge(bot,record))
            await _private_text(bot,uid,"收到，处理好了会私聊你。")
        elif parts[0].startswith(("+","-")):
            if not admin:
                await contest_cmd.finish()
            action=parts[0][0]
            identifier=text[1:].strip()
            record=store.selected_contest(bot_id=str(bot.self_id),user_id=uid)
            if record["status"]!="scheduled" or time.time()>=record["start_at"]:
                raise store.ContestError("比赛已开始、已结束或没准备好，不能修改。")
            item=None
            if action=="-":
                from bot.services.stars import normalize_problem_id
                normalized=normalize_problem_id(identifier)
                item=next((it for it in record["items"] if identifier.casefold() in {it["canonical"].casefold(),it["key"].casefold(),it["url"].casefold()}
                           or normalized and normalized.source==it["source"] and normalized.task.lower()==it["key"].lower()),None)
            if item is None:
                item=await problems.resolve_problem(identifier)
            if action=="+":
                await problems.prepare_problem(record["id"],item)
                items=[*record["items"],item]
            else:
                items=[it for it in record["items"] if it["uid"]!=item["uid"]]
                if len(items)==len(record["items"]):
                    raise store.ContestError("这道题不在题单里。")
            updated=store.replace_items(record["id"],items,bot_id=str(bot.self_id))
            await _private_text(bot,uid,store.admin_text(updated))
        elif ":" in parts[0]:
            if not admin:
                await contest_cmd.finish()
            spec=parse_contest_spec(text)
            record=store.create_contest(spec,bot_id=str(bot.self_id),creator_id=uid)
            await _private_text(bot,uid,f"{spec.name} 建好了，ID {store.contest_id(record)}。我先随机选题，选好后把题单发给你。")
            _track(record["id"],_prepare(bot,record))
        elif len(parts)==1:
            cid=store.resolve_id(parts[0],bot_id=str(bot.self_id))
            store.start_due_contests()
            if admin:
                record=store.select_contest(cid,bot_id=str(bot.self_id),user_id=uid)
                await _private_text(bot,uid,store.admin_text(record,official=bool(record["official_order"]))+"\n"+dispatch.summary(cid))
            else:
                record=store.get_contest(cid,bot_id=str(bot.self_id))
                await _private_text(bot,uid,f"{record['spec'].name} · {store.contest_code(cid)}\n"
                    f"共{len(record['items'])}题，{record['spec'].duration}min。开赛后私聊 /current A 看题、/submit A 思路 提交。")
        else:
            raise store.ContestError("命令没读懂，发 /contest help 看一下。")
    except FinishedException:
        raise
    except (ValueError,store.ContestError) as exc:
        await _private_text(bot,uid,str(exc))
    except Exception as exc:
        logger.warning(f"Contest command failed ({type(exc).__name__})")
        await _private_text(bot,uid,"这次没处理好，稍后再试一下。")
    await contest_cmd.finish()


@rating_cmd.handle()
async def handle_rating(bot: Bot,event: MessageEvent,args: Message=CommandArg()):
    if not isinstance(event,PrivateMessageEvent) and not (is_superuser(event) or algo_enabled_for_event(event)):
        await rating_cmd.finish()
    _remember_route(bot,event)
    await _event_text(bot,event,board.rating_text(str(bot.self_id),str(event.user_id)))
    await rating_cmd.finish()


@set_cmd.handle()
async def handle_set(bot: Bot,event: MessageEvent,args: Message=CommandArg()):
    if not is_superuser(event):
        await set_cmd.finish()
    parts=args.extract_plain_text().split()
    try:
        if len(parts)>=2 and parts[0].lower()=="rating" and parts[1].lower()=="all" and len(parts) in {2,3}:
            value=int(parts[2]) if len(parts)==3 else store.initial_rating(str(bot.self_id))
            count=play.reset_account_ratings(str(bot.self_id),value,actor_id=str(event.user_id))
            await _event_text(bot,event,f"默认AQ Rating改成{value}了，{count}个人的分数也一起改了，新用户从这个分数开始。")
        elif len(parts)==3 and parts[0].lower()=="rating":
            before,after=play.set_account_rating(str(bot.self_id),parts[1],int(parts[2]),actor_id=str(event.user_id))
            await _event_text(bot,event,f"{parts[1]} 的AQ Rating：{before} → {after}。")
        else:
            raise store.ContestError("用法：/set rating 用户uid 新rating，或 /set rating all [统一值]。")
    except (ValueError,store.ContestError) as exc:
        await _event_text(bot,event,str(exc))
    await set_cmd.finish()


async def _pdf_to_groups(bot,record,groups):
    cid=record["id"]
    pending=[gid for gid in groups if not play.delivery_sent(cid,"pdf-v2","group:"+gid)
             and dispatch.status(cid,gid,"pdf")!="skipped"]
    if not pending or time.monotonic()<_retry_after.get((cid,"pdf-build"),0):
        return
    task=_pdf_jobs.get(cid)
    if task is not None and task.cancelled():
        _pdf_jobs.pop(cid,None)
        task=None
    if task is None:
        async def build():
            return await asyncio.wait_for(booklet.render_booklet(record),timeout=180)
        _pdf_jobs[cid]=asyncio.create_task(build())
        _pdf_jobs[cid].add_done_callback(lambda completed:None if completed.cancelled() else completed.exception())
        return
    if not task.done():
        return
    try:
        path=task.result()
    except Exception as exc:
        _pdf_jobs.pop(cid,None)
        _retry_after[(cid,"pdf-build")]=time.monotonic()+30
        logger.warning(f"Contest PDF failed ({type(exc).__name__})")
        if not play.delivery_sent(cid,"pdf-error",record["creator_id"]):
            await _private_text(bot,record["creator_id"],f"{store.contest_code(cid)} 的PDF还没生成好，会自动重试；选手仍可私聊 /current A 看题。")
            play.mark_delivery(cid,"pdf-error",record["creator_id"])
        return
    for gid in pending:
        if dispatch.status(cid,gid,"pdf")!="ready":
            continue
        try:
            store.get_contest(cid)
            if play.delivery_sent(cid,"pdf","group:"+gid):
                replacement={**record,"deleted_at":int(time.time())}
                for reference in booklet.pending_booklet_deletions(replacement):
                    if reference["group_id"]==gid:
                        await asyncio.wait_for(booklet.delete_group_booklet(bot,replacement,reference),timeout=dispatch.api_timeout())
            await asyncio.wait_for(booklet.upload_group_booklet(bot,gid,path,record["spec"].name,contest_id=cid),timeout=dispatch.api_timeout())
            play.mark_delivery(cid,"pdf","group:"+gid)
            play.mark_delivery(cid,"pdf-v2","group:"+gid)
            dispatch.success(cid,gid,"pdf")
        except store.ContestError:
            return
        except Exception as exc:
            logger.warning(f"Contest PDF group upload failed ({type(exc).__name__})")
            dispatch.failure(cid,gid,"pdf")


async def _delete_booklets(bot,record):
    complete=True
    cid=record["id"]
    for reference in booklet.pending_booklet_deletions(record):
        gid=reference["group_id"]
        state=dispatch.status(cid,gid,"delete-pdf")
        if state=="skipped":
            continue
        if state=="waiting":
            complete=False
            continue
        try:
            await asyncio.wait_for(booklet.delete_group_booklet(bot,record,reference),timeout=dispatch.api_timeout())
            dispatch.success(cid,gid,"delete-pdf")
        except Exception as exc:
            logger.warning(f"Contest PDF deletion failed ({type(exc).__name__})")
            if not dispatch.failure(cid,gid,"delete-pdf"):
                complete=False
    booklet.delete_local_booklet(cid)
    return complete


async def _maintain_contest(bot,record,groups):
    cid=record["id"]
    record=store.get_contest(cid,bot_id=str(bot.self_id),include_deleted=True)
    now=time.time()
    if record["status"]=="deleted":
        _pending_tables.pop((cid,"freeze"),None)
        _pending_tables.pop((cid,"ratings"),None)
        suffix="已结算的Rating保留。" if play.has_settlement(cid) else "不再接受提交，也不再滚榜和结算Rating。"
        cleaned=await _delete_booklets(bot,record)
        if await _broadcast(bot,record,groups,"notice:cancelled",
            f"{record['spec'].name} · {store.contest_code(cid)} 已取消（原定{format_time(record['start_at'])}）。\n{suffix}") and cleaned:
            store.mark_maintenance_done(cid)
            play.prune_public_messages(cid)
        return
    if record["status"]=="failed":
        delivered=await _broadcast(bot,record,groups,f"notice:failed:{record['preparation_attempt']}",
            f"{record['spec'].name} · {store.contest_code(cid)} 题目还没准备好，先暂停开赛提醒，等管理员处理。")
        if delivered and now>=record["end_at"]:
            store.mark_maintenance_done(cid)
            play.prune_public_messages(cid)
        return
    if record["preparation_attempt"]>1 and record["status"]=="scheduled":
        await _broadcast(bot,record,groups,f"notice:restored:{record['preparation_attempt']}",
            f"{record['spec'].name} · {store.contest_code(cid)} 已准备好，按原定时间开赛。")
    for kind in notices.due_notices(record,now):
        await _broadcast(bot,record,groups,"notice:"+kind,notices.notice_text(record,kind))
    if record["official_order"] and not record["start_notified"]:
        key=(cid,"admin-start")
        if time.monotonic()>=_retry_after.get(key,0):
            try:
                await _private_text(bot,record["creator_id"],store.admin_text(record,official=True))
                store.mark_start_notified(cid)
                _retry_after.pop(key,None)
            except Exception:
                _retry_after[key]=time.monotonic()+30
    names=await _contest_names(bot,cid) if record["status"] in {"running","ended"} else {}
    if record["status"] in {"running","ended"} and record["official_order"]:
        if cid not in _pdf_delivery_jobs:
            _track(cid,_pdf_to_groups(bot,record,groups),bucket=_pdf_delivery_jobs)
        if record["spec"].frozen and now>=record["spec"].freeze_at and not board.roll_complete(cid):
            await _broadcast(bot,record,groups,"freeze",lambda:rendering.render_standings(cid,bot_id=str(bot.self_id),names=names))
    if record["status"]!="ended":
        return
    if not play.ready_for_publication(cid):
        if not play.delivery_sent(cid,"needs-rejudge",record["creator_id"]):
            await _private_text(bot,record["creator_id"],f"{store.contest_code(cid)} 已结束，仍有提交在判或未确定。未确定的可用 /contest rejudge {store.contest_code(cid)} 重判，先不滚榜结算。")
            play.mark_delivery(cid,"needs-rejudge",record["creator_id"])
        return
    event=board.next_roll_event(cid,now=now)
    if event:
        if await _broadcast(bot,record,groups,f"roll:{event['number']}",f"{record['spec'].name} · 滚榜\n{event['text']}"):
            board.acknowledge_roll_event(cid,event["number"],now=time.time())
        return
    if not board.roll_complete(cid):
        return
    _pending_tables.pop((cid,"freeze"),None)
    if not await _broadcast(bot,record,groups,"final-rank",lambda:rendering.render_standings(cid,bot_id=str(bot.self_id),names=names,final=True)):
        return
    if not await _broadcast(bot,record,groups,"problem-ids",board.problems_text(record)):
        return
    board.mark_published(cid)
    results=play.settle_contest(cid)
    if results is None:
        return
    play.finalize_settled_contest(cid)
    if not await _broadcast(bot,record,groups,"ratings",lambda:rendering.render_ratings(record,results,names)):
        return
    all_sent=True
    for uid,result in results.items():
        if play.delivery_sent(cid,"result",uid):
            continue
        key=(cid,"private-result",uid)
        if time.monotonic()<_retry_after.get(key,0):
            all_sent=False
            continue
        try:
            await _private_notice(bot,uid,await rendering.render_ratings(record,results,names,user_id=uid))
            play.mark_delivery(cid,"result",uid)
            _retry_after.pop(key,None)
        except Exception:
            all_sent=False
            _retry_after[key]=time.monotonic()+30
    pdf_sent=all(play.delivery_sent(cid,"pdf-v2","group:"+gid) or dispatch.status(cid,gid,"pdf")=="skipped" for gid in groups)
    if all_sent and pdf_sent:
        store.mark_maintenance_done(cid)
        _name_cache.pop(cid,None)
        play.prune_public_messages(cid)
        task=_pdf_jobs.pop(cid,None)
        if task and not task.done():
            task.cancel()
        for key in list(_user_locks):
            if key[0]==cid:
                _user_locks.pop(key,None)
        for key in list(_retry_after):
            if key[0]==cid:
                _retry_after.pop(key,None)


async def _tick(*,wait: bool=False):
    store.start_due_contests()
    waiting=[]
    for bot in get_bots().values():
        groups=await _enabled_groups(bot)
        for alert in dispatch.pending_alerts(str(bot.self_id)):
            key=(alert["contest_id"],alert["group_id"],alert["channel"])
            if key not in _delivery_alert_jobs:
                _track(key,_delivery_alert(bot,alert),bucket=_delivery_alert_jobs)
        for record in store.pending_contests(str(bot.self_id)):
            cid=record["id"]
            if cid not in _runtime_jobs:
                waiting.append(_track(cid,_maintain_contest(bot,record,groups),bucket=_runtime_jobs))
    if wait and waiting:
        await asyncio.gather(*waiting)


async def _loop():
    while True:
        try:
            await _tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(f"Contest maintenance failed ({type(exc).__name__})")
        await asyncio.sleep(.5)


@get_driver().on_startup
async def startup():
    global _runtime_task
    if _runtime_task is not None and not _runtime_task.done():
        return
    store.recover_preparations()
    play.recover_pending_submissions()
    _runtime_task=asyncio.create_task(_loop())


@get_driver().on_shutdown
async def shutdown():
    tasks=list({task for bucket in (_jobs,_runtime_jobs,_pdf_jobs,_pdf_delivery_jobs,_judge_jobs,_delivery_alert_jobs) for task in bucket.values()})
    if _runtime_task:
        tasks.append(_runtime_task)
    for task in tasks:
        task.cancel()
    for task in tasks:
        with suppress(asyncio.CancelledError,Exception):
            await task
    _pending_tables.clear()
