"""Persistent per-contest delivery backoff; failed groups cannot block forever."""
from __future__ import annotations

import math
import os
import time

from bot.services.contest_store import connection,_get,ContestError


def _number(key: str,default: float,minimum: float,maximum: float) -> float:
    try:
        value=float(os.getenv(key,str(default)))
        return min(maximum,max(minimum,value)) if math.isfinite(value) else default
    except ValueError:
        return default


def api_timeout() -> float:
    return _number("CONTEST_GROUP_API_TIMEOUT_SECONDS",10,1,120)


def retry_seconds() -> float:
    return _number("CONTEST_GROUP_RETRY_SECONDS",30,1,3600)


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS contest_group_delivery_state(
        contest_id INTEGER,group_id TEXT,channel TEXT,failures INTEGER NOT NULL DEFAULT 0,
        retry_at REAL NOT NULL DEFAULT 0,skipped INTEGER NOT NULL DEFAULT 0,
        reason TEXT NOT NULL DEFAULT '',notified INTEGER NOT NULL DEFAULT 0,alert_retry_at REAL NOT NULL DEFAULT 0,
        PRIMARY KEY(contest_id,group_id,channel))""")


def status(cid: int,gid: str,channel: str="text") -> str:
    with connection() as db:
        _schema(db)
        row=db.execute("SELECT * FROM contest_group_delivery_state WHERE contest_id=? AND group_id=? AND channel=?",(cid,str(gid),channel)).fetchone()
        if row and row["skipped"]:
            return "skipped"
        return "waiting" if row and row["retry_at"]>time.time() else "ready"


def failure(cid: int,gid: str,channel: str="text") -> bool:
    """Only a real failed attempt increments this counter. Returns suspended."""
    limit=int(_number("CONTEST_GROUP_FAILURE_LIMIT",3,1,20))
    with connection() as db:
        _schema(db)
        db.execute("INSERT OR IGNORE INTO contest_group_delivery_state(contest_id,group_id,channel) VALUES(?,?,?)",(cid,str(gid),channel))
        row=db.execute("SELECT * FROM contest_group_delivery_state WHERE contest_id=? AND group_id=? AND channel=?",(cid,str(gid),channel)).fetchone()
        if row["skipped"]:
            return True
        count=row["failures"]+1
        skipped=count>=limit
        db.execute("""UPDATE contest_group_delivery_state SET failures=?,retry_at=?,skipped=?,reason=?,notified=0
            WHERE contest_id=? AND group_id=? AND channel=?""",
            (count,time.time()+retry_seconds(),int(skipped),"连续发送失败" if skipped else "",cid,str(gid),channel))
        return skipped


def success(cid: int,gid: str,channel: str="text"):
    with connection() as db:
        _schema(db)
        # A late successful response must not undo an administrator's skip.
        db.execute("UPDATE contest_group_delivery_state SET failures=0,retry_at=0 WHERE contest_id=? AND group_id=? AND channel=?",(cid,str(gid),channel))


def set_skipped(cid: int,gid: str,*,bot_id: str,skip: bool):
    if not str(gid).isascii() or not str(gid).isdecimal() or int(gid)<=0:
        raise ContestError("群号要填正整数。")
    gid=str(int(gid))
    with connection() as db:
        _get(db,cid,bot_id,include_deleted=True)
        _schema(db)
        for channel in (("text","pdf") if skip else ("text","pdf","delete-pdf")):
            db.execute("INSERT OR IGNORE INTO contest_group_delivery_state(contest_id,group_id,channel) VALUES(?,?,?)",(cid,str(gid),channel))
            db.execute("""UPDATE contest_group_delivery_state SET failures=0,retry_at=0,skipped=?,reason=?,notified=?,alert_retry_at=0
                WHERE contest_id=? AND group_id=? AND channel=?""",
                (int(skip),"超管手动跳过" if skip else "",int(skip),cid,str(gid),channel))
        if not skip:
            db.execute("UPDATE contests SET maintenance_done=0,cancel_notice_pending=CASE WHEN status='deleted' THEN 1 ELSE cancel_notice_pending END WHERE id=?",(cid,))


def pending_alerts(bot_id: str):
    with connection() as db:
        _schema(db)
        return [dict(row) for row in db.execute("""SELECT d.*,c.creator_id,c.bot_id FROM contest_group_delivery_state d
            JOIN contests c ON c.id=d.contest_id WHERE c.bot_id=? AND d.skipped=1 AND d.notified=0 AND d.alert_retry_at<=?""",(str(bot_id),time.time()))]


def alert_result(cid: int,gid: str,channel: str,*,sent: bool):
    with connection() as db:
        _schema(db)
        db.execute("UPDATE contest_group_delivery_state SET notified=?,alert_retry_at=? WHERE contest_id=? AND group_id=? AND channel=?",
            (int(sent),0 if sent else time.time()+retry_seconds(),cid,str(gid),channel))


def summary(cid: int) -> str:
    with connection() as db:
        _schema(db)
        rows=db.execute("SELECT group_id,channel,reason FROM contest_group_delivery_state WHERE contest_id=? AND skipped=1 ORDER BY group_id,channel",(cid,)).fetchall()
        return "\n".join(f"群 {row['group_id']} 的{'文字通知' if row['channel']=='text' else 'PDF'}已暂停：{row['reason']}。" for row in rows)
