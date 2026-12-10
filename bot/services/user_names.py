"""QQ usernames for all rendered output; group cards are never display names."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import time

from bot.services.paths import runtime_data_dir

PROFILE_DB_PATH = runtime_data_dir()/"users/names.sqlite3"


@contextmanager
def _db():
    PROFILE_DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(PROFILE_DB_PATH,timeout=10) as db:
        db.execute("CREATE TABLE IF NOT EXISTS profiles(bot_id TEXT,user_id TEXT,nickname TEXT,updated_at REAL,PRIMARY KEY(bot_id,user_id))")
        yield db


def _name(value,uid):
    value=" ".join(str(value or "").split())[:80]
    return value if value and value not in {str(uid),f"用户 {uid}"} else ""


def remember_user_name(bot_id: str,user_id: str,nickname) -> None:
    value=_name(nickname,user_id)
    if value:
        with _db() as db:
            db.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?,?)",(str(bot_id),str(user_id),value,time.time()))


async def resolve_user_name(bot,user_id: str,*,event=None) -> str:
    uid,bid=str(user_id),str(bot.self_id)
    sender=getattr(event,"sender",None)
    event_name=_name(getattr(sender,"nickname",None),uid) if str(getattr(event,"user_id",""))==uid else ""
    with _db() as db:
        row=db.execute("SELECT nickname,updated_at FROM profiles WHERE bot_id=? AND user_id=?",(bid,uid)).fetchone()
    if row and row[1]>time.time()-600:
        return row[0]
    name=""
    try:
        result=await asyncio.wait_for(bot.call_api("get_stranger_info",user_id=int(uid),no_cache=False),timeout=6)
        if isinstance(result,dict):
            data=result.get("data",result)
            if isinstance(data,dict):
                name=_name(data.get("nickname") or data.get("nick") or data.get("user_name"),uid)
    except Exception:
        pass
    name=name or event_name or (row[0] if row else "")
    if name:
        with _db() as db:
            db.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?,?)",(bid,uid,name,time.time()))
    return name or f"用户 {uid}"


async def resolve_user_names(bot,user_ids,*,event=None) -> dict[str,str]:
    ids=list(dict.fromkeys(str(uid) for uid in user_ids))
    names={}
    for offset in range(0,len(ids),8):
        batch=ids[offset:offset+8]
        values=await asyncio.gather(*(resolve_user_name(bot,uid,event=event) for uid in batch))
        names.update(zip(batch,values))
    return names
