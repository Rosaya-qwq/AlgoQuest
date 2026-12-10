"""Private contest submission records, penalty accounting and idempotent settlement."""
from __future__ import annotations

from dataclasses import asdict,dataclass
import json
import time

from bot.services.contest_store import ContestError, _get, connection, ordered_items, disqualified, initial_rating
from bot.services.rating import Contestant, ContestProblem, ProblemResult, rate_contest

MAX_CHAIN_LENGTH=20
MAX_TEXT_CHARS=48000


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS contest_submissions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,contest_id INTEGER NOT NULL,user_id TEXT NOT NULL,
        problem_uid TEXT NOT NULL,message_id TEXT NOT NULL,parent_id TEXT,received_at INTEGER NOT NULL,
        solution TEXT NOT NULL,verdict TEXT NOT NULL,
        UNIQUE(contest_id,user_id,message_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS contest_settlements(
        contest_id INTEGER PRIMARY KEY,results TEXT NOT NULL,calibrated INTEGER NOT NULL DEFAULT 0)""")
    if 'solved_imported' not in {row['name'] for row in db.execute('PRAGMA table_info(contest_settlements)')}:
        db.execute('ALTER TABLE contest_settlements ADD COLUMN solved_imported INTEGER NOT NULL DEFAULT 0')
    db.execute("CREATE INDEX IF NOT EXISTS contest_submission_results ON contest_submissions(contest_id,user_id,problem_uid,received_at,id)")


def _problem(record,index: int):
    items=ordered_items(record,official=True)
    if not 1<=index<=len(items):
        raise ContestError("题目序号不对。")
    return items[index-1]


def participant_contest(cid: int, *, bot_id: str,user_id: str):
    with connection() as db:
        record=_get(db,cid,bot_id)
        if disqualified(db,cid,user_id):
            raise ContestError("你已从这场比赛除名。")
        return record


def begin_submission(
    cid: int,index: int,*,bot_id: str,user_id: str,message_id: int|str,solution: str,
    received_at: int,reply_id: int|str|None=None,
    display_name: str="",
):
    with connection() as db:
        _schema(db)
        record=_get(db,cid,bot_id)
        if not record["start_at"]<=received_at<record["end_at"] or record["status"]!="running":
            raise ContestError("现在不在这场比赛的提交时间内。")
        if disqualified(db,cid,user_id):
            raise ContestError("你已从这场比赛除名。")
        item=_problem(record,index)
        if reply_id is not None:
            raise ContestError('比赛不支持引用提交，每次请写完整思路。')
        existing=db.execute("SELECT * FROM contest_submissions WHERE contest_id=? AND user_id=? AND message_id=?",
                            (cid,str(user_id),str(message_id))).fetchone()
        if existing:
            return dict(existing),item,None
        if db.execute("SELECT 1 FROM contest_submissions WHERE contest_id=? AND user_id=? AND problem_uid=? AND verdict='ACCEPTED'",
                      (cid,str(user_id),item["uid"])).fetchone():
            raise ContestError("这题已经过了。")
        parent=None
        solution=solution.strip()
        combined=solution
        if not combined:
            raise ContestError("这次没写提交内容，请在 /submit 后直接写完整思路。")
        if len(combined)>MAX_TEXT_CHARS:
            raise ContestError("提交太长了，整理到48000字以内再交。")
        snapshot=db.execute("SELECT rating FROM contest_rating_snapshots WHERE contest_id=? AND user_id=?",(cid,str(user_id))).fetchone()
        pre_rating=snapshot["rating"] if snapshot is not None else record["initial_rating"]
        db.execute("INSERT OR IGNORE INTO registrations VALUES(?,?,?,?)",(cid,str(user_id),received_at,pre_rating))
        db.execute("UPDATE registrations SET pre_rating=COALESCE(pre_rating,?) WHERE contest_id=? AND user_id=?",(pre_rating,cid,str(user_id)))
        db.execute("INSERT OR IGNORE INTO contest_accounts VALUES(?,?,?)",(str(bot_id),str(user_id),record["initial_rating"]))
        name=" ".join(str(display_name or user_id).split())[:80]
        db.execute("INSERT OR REPLACE INTO contest_display_names VALUES(?,?,?)",(cid,str(user_id),name))
        cursor=db.execute("""INSERT INTO contest_submissions
            (contest_id,user_id,problem_uid,message_id,parent_id,received_at,solution,verdict)
            VALUES(?,?,?,?,?,?,?,'PENDING')""",
            (cid,str(user_id),item["uid"],str(message_id),parent,received_at,solution))
        row=db.execute("SELECT * FROM contest_submissions WHERE id=?",(cursor.lastrowid,)).fetchone()
        return dict(row),item,combined


@dataclass(frozen=True)
class SubmissionFinish:
    applied: bool
    cancelled_ids: tuple[int,...]=()


def _cancel_later(db,row) -> tuple[int,...]:
    later=db.execute("""SELECT id FROM contest_submissions WHERE contest_id=? AND user_id=? AND problem_uid=?
        AND (received_at>? OR (received_at=? AND id>?)) AND verdict IN ('PENDING','UNCERTAIN')""",
        (row["contest_id"],row["user_id"],row["problem_uid"],row["received_at"],row["received_at"],row["id"])).fetchall()
    ids=tuple(item["id"] for item in later)
    db.executemany("UPDATE contest_submissions SET verdict='CANCELLED',solution='' WHERE id=?",((sid,) for sid in ids))
    return ids


def _can_judge(db,row) -> bool:
    if row is None or row["verdict"]!="PENDING":
        return False
    contest=db.execute("SELECT status FROM contests WHERE id=?",(row["contest_id"],)).fetchone()
    if contest is None or contest["status"]=="deleted" or disqualified(db,row["contest_id"],row["user_id"]):
        db.execute("UPDATE contest_submissions SET verdict='CANCELLED',solution='' WHERE id=?",(row["id"],))
        return False
    earlier=db.execute("""SELECT * FROM contest_submissions WHERE contest_id=? AND user_id=? AND problem_uid=?
        AND verdict='ACCEPTED' AND (received_at<? OR (received_at=? AND id<?)) ORDER BY received_at,id LIMIT 1""",
        (row["contest_id"],row["user_id"],row["problem_uid"],row["received_at"],row["received_at"],row["id"])).fetchone()
    if earlier:
        _cancel_later(db,earlier)
        return False
    return True


def submission_can_judge(submission_id: int) -> bool:
    with connection() as db:
        _schema(db)
        return _can_judge(db,db.execute("SELECT * FROM contest_submissions WHERE id=?",(submission_id,)).fetchone())


def submission_cancelled(submission_id: int) -> bool:
    with connection() as db:
        _schema(db)
        row=db.execute("SELECT verdict FROM contest_submissions WHERE id=?",(submission_id,)).fetchone()
        return bool(row and row["verdict"]=="CANCELLED")


def finish_submission(submission_id: int, verdict: str) -> SubmissionFinish:
    if verdict not in {"ACCEPTED","WRONG_ANSWER","INCOMPLETE","UNCERTAIN"}:
        verdict="UNCERTAIN"
    with connection() as db:
        _schema(db)
        row=db.execute("SELECT * FROM contest_submissions WHERE id=?",(submission_id,)).fetchone()
        if not _can_judge(db,row):
            return SubmissionFinish(False)
        db.execute("UPDATE contest_submissions SET verdict=? WHERE id=? AND verdict='PENDING'",(verdict,submission_id))
        return SubmissionFinish(True,_cancel_later(db,row) if verdict=="ACCEPTED" else ())


def _results_for_user(db,record,user_id: str):
    spec=record["spec"]
    output={}
    uncertain=False
    for item in record["items"]:
        rows=db.execute("""SELECT * FROM contest_submissions WHERE contest_id=? AND user_id=?
            AND problem_uid=? ORDER BY received_at,id""",(record["id"],user_id,item["uid"])).fetchall()
        before_wrong=0
        accepted=None
        unresolved=False
        for row in rows:
            if not record["start_at"]<=row["received_at"]<record["end_at"]:
                continue
            if row["verdict"]=="ACCEPTED":
                accepted=row
                break
            if row["verdict"] in {"WRONG_ANSWER","INCOMPLETE"}:
                before_wrong+=1
            elif row["verdict"] in {"PENDING","UNCERTAIN"}:
                unresolved=True
        if accepted:
            penalty=((accepted["received_at"]-record["start_at"])//60)*60+before_wrong*spec.penalty*60
            output[item["uid"]]=ProblemResult(True,penalty,accepted["received_at"]-record["start_at"])
        else:
            output[item["uid"]]=ProblemResult(False)
        uncertain |= unresolved
    return output,uncertain


def settle_contest(cid: int):
    """Apply each CF-style settlement once; uncertain/pending judging blocks it."""
    with connection() as db:
        _schema(db)
        record=_get(db,cid)
        if record["status"]!="ended" or time.time()<record["end_at"]:
            return None
        previous=db.execute("SELECT * FROM contest_settlements WHERE contest_id=?",(cid,)).fetchone()
        if previous:
            return json.loads(previous["results"])
        from bot.services.contest_board import is_published
        if not is_published(db,cid):
            return None
        entrants=entry_rows(db,cid)
        contestants=[]
        for entrant in entrants:
            results,uncertain=_results_for_user(db,record,entrant["user_id"])
            if uncertain:
                return None
            contestants.append(Contestant(entrant["user_id"],entrant["pre_rating"] if entrant["pre_rating"] is not None else record["initial_rating"],results))
        changes=rate_contest([ContestProblem(item["uid"],item["rating"]) for item in record["items"]],contestants)
        payload={uid:asdict(change) for uid,change in changes.items()}
        for uid,change in changes.items():
            db.execute("INSERT OR IGNORE INTO contest_accounts VALUES(?,?,?)",(record["bot_id"],uid,record["initial_rating"]))
            before=db.execute("SELECT rating FROM contest_accounts WHERE bot_id=? AND user_id=?",(record["bot_id"],uid)).fetchone()["rating"]
            payload[uid]["before_rating"]=int(before)
            payload[uid]["new_rating"]=int(before)+change.delta
            db.execute("UPDATE contest_accounts SET rating=rating+? WHERE bot_id=? AND user_id=?",
                       (change.delta,record["bot_id"],uid))
        db.execute("INSERT INTO contest_settlements(contest_id,results) VALUES(?,?)",(cid,json.dumps(payload)))
    return payload


def finalize_settled_contest(cid: int):
    """Clear obsolete text after durable settlement; never change difficulty."""
    with connection() as db:
        _schema(db)
        row=db.execute("SELECT * FROM contest_settlements WHERE contest_id=?",(cid,)).fetchone()
        if row is None or (row["calibrated"] and row['solved_imported']):
            return
        record=_get(db,cid,include_deleted=True)
        accepted={}
        if not row['solved_imported']:
            for uid in json.loads(row['results']):
                results,_=_results_for_user(db,record,uid)
                accepted[uid]=[item for item in record['items'] if results[item['uid']].accepted]
    from bot.services.submission import record_contest_passes
    record_contest_passes(record['bot_id'],cid,accepted)
    with connection() as db:
        _schema(db)
        # Keep the prototype column as an idempotent cleanup flag.
        db.execute("UPDATE contest_settlements SET calibrated=1,solved_imported=1 WHERE contest_id=?",(cid,))
        db.execute("UPDATE contest_submissions SET solution='' WHERE contest_id=?",(cid,))


calibrate_settled_contest = finalize_settled_contest


def import_finished_passes(bot_id: str):
    with connection() as db:
        _schema(db)
        ids=[row[0] for row in db.execute('SELECT s.contest_id FROM contest_settlements s JOIN contests c ON c.id=s.contest_id WHERE c.bot_id=? AND s.solved_imported=0',(str(bot_id),))]
    for cid in ids: finalize_settled_contest(cid)


def ended_contests(bot_id: str):
    with connection() as db:
        return [row["id"] for row in db.execute("SELECT id FROM contests WHERE bot_id=? AND status='ended'",(str(bot_id),))]


def recover_pending_submissions():
    with connection() as db:
        _schema(db)
        db.execute("UPDATE contest_submissions SET verdict='UNCERTAIN' WHERE verdict='PENDING'")


def unresolved_submissions(cid: int):
    with connection() as db:
        _schema(db)
        record=_get(db,cid)
        if record["status"]!="ended":
            raise ContestError("结束后再重判未确定的提交。")
        return [dict(row) for row in db.execute(
            """SELECT * FROM contest_submissions s WHERE contest_id=? AND verdict='UNCERTAIN'
                AND NOT EXISTS(SELECT 1 FROM contest_dq d WHERE d.contest_id=s.contest_id AND d.user_id=s.user_id)
                ORDER BY received_at,id""",(cid,))]


def submission_text(submission_id: int) -> str:
    with connection() as db:
        _schema(db)
        row=db.execute("SELECT * FROM contest_submissions WHERE id=?",(submission_id,)).fetchone()
        if row is None:
            raise ContestError("提交记录不存在。")
        parts=[]
        visited=set()
        current=row
        while current is not None:
            if current["id"] in visited or len(visited)>=MAX_CHAIN_LENGTH:
                raise ContestError("引用链异常。")
            visited.add(current["id"])
            parts.append(current["solution"])
            parent=current["parent_id"]
            if parent is None:
                break
            current=db.execute("""SELECT * FROM contest_submissions WHERE contest_id=? AND user_id=?
                AND problem_uid=? AND message_id=?""",
                (row["contest_id"],row["user_id"],row["problem_uid"],parent)).fetchone()
            if current is None:
                raise ContestError("引用链不完整。")
        return "\n\n".join(part for part in reversed(parts) if part.strip())


def mark_pending(submission_id: int):
    with connection() as db:
        _schema(db)
        db.execute("UPDATE contest_submissions SET verdict='PENDING' WHERE id=? AND verdict='UNCERTAIN'",(submission_id,))


def delivery_sent(cid: int, kind: str, user_id: str) -> bool:
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS contest_deliveries(
            contest_id INTEGER,event TEXT,user_id TEXT,PRIMARY KEY(contest_id,event,user_id))""")
        return db.execute("SELECT 1 FROM contest_deliveries WHERE contest_id=? AND event=? AND user_id=?",
                          (cid,kind,user_id)).fetchone() is not None


def mark_delivery(cid: int,kind: str,user_id: str):
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS contest_deliveries(
            contest_id INTEGER,event TEXT,user_id TEXT,PRIMARY KEY(contest_id,event,user_id))""")
        db.execute("INSERT OR IGNORE INTO contest_deliveries VALUES(?,?,?)",(cid,kind,user_id))


def public_message(cid: int,kind: str,text: str) -> str:
    """Freeze an announcement's body so retries/chunking stay identical."""
    with connection() as db:
        db.execute("CREATE TABLE IF NOT EXISTS contest_public_messages(contest_id INTEGER,event TEXT,body TEXT,PRIMARY KEY(contest_id,event))")
        db.execute("INSERT OR IGNORE INTO contest_public_messages VALUES(?,?,?)",(cid,kind,text))
        return db.execute("SELECT body FROM contest_public_messages WHERE contest_id=? AND event=?",(cid,kind)).fetchone()["body"]


def prune_public_messages(cid: int):
    with connection() as db:
        db.execute("CREATE TABLE IF NOT EXISTS contest_public_messages(contest_id INTEGER,event TEXT,body TEXT,PRIMARY KEY(contest_id,event))")
        db.execute("DELETE FROM contest_public_messages WHERE contest_id=?",(cid,))


def account_rating(bot_id: str,user_id: str) -> int:
    with connection() as db:
        row=db.execute("SELECT rating FROM contest_accounts WHERE bot_id=? AND user_id=?",(str(bot_id),str(user_id))).fetchone()
        return row["rating"] if row else initial_rating(bot_id,db=db)


def account_ratings(bot_id: str) -> dict[str,int]:
    """Current integer ratings for this bot; querying never enrolls new users."""
    with connection() as db:
        return {row["user_id"]:int(row["rating"]) for row in db.execute(
            "SELECT user_id,rating FROM contest_accounts WHERE bot_id=?",(str(bot_id),))}


def has_settlement(cid: int) -> bool:
    with connection() as db:
        _schema(db)
        return db.execute("SELECT 1 FROM contest_settlements WHERE contest_id=?",(cid,)).fetchone() is not None


def entry_rows(db,cid: int):
    """Only actual submissions enroll; zero solves still counts, DQ never does."""
    _schema(db)
    return db.execute("""SELECT r.* FROM registrations r WHERE r.contest_id=?
        AND EXISTS(SELECT 1 FROM contest_submissions s WHERE s.contest_id=r.contest_id AND s.user_id=r.user_id)
        AND NOT EXISTS(SELECT 1 FROM contest_dq d WHERE d.contest_id=r.contest_id AND d.user_id=r.user_id)
        ORDER BY r.user_id""",(cid,)).fetchall()


def ready_for_publication(cid: int) -> bool:
    with connection() as db:
        _schema(db)
        record=_get(db,cid)
        if record["status"]!="ended" or time.time()<record["end_at"]:
            return False
        accepted=set()
        rows=db.execute("""SELECT s.user_id,s.problem_uid,s.verdict FROM contest_submissions s
            JOIN registrations r ON r.contest_id=s.contest_id AND r.user_id=s.user_id
            WHERE s.contest_id=? AND s.received_at>=? AND s.received_at<?
            AND NOT EXISTS(SELECT 1 FROM contest_dq d WHERE d.contest_id=s.contest_id AND d.user_id=s.user_id)
            ORDER BY s.user_id,s.problem_uid,s.received_at,s.id""",(cid,record["start_at"],record["end_at"]))
        for row in rows:
            key=(row["user_id"],row["problem_uid"])
            if key in accepted:
                continue
            if row["verdict"] in {"PENDING","UNCERTAIN"}:
                return False
            if row["verdict"]=="ACCEPTED":
                accepted.add(key)
        return True


def set_account_rating(bot_id: str,user_id: str,value: int,*,actor_id: str):
    if not str(user_id).isdecimal() or int(user_id)<=0 or type(value) is not int or abs(value)>1000000:
        raise ContestError("uid 要有效，Rating 填 -1000000 到 1000000 之间的整数。")
    with connection() as db:
        old=db.execute("SELECT rating FROM contest_accounts WHERE bot_id=? AND user_id=?",(str(bot_id),str(user_id))).fetchone()
        before=old["rating"] if old else initial_rating(bot_id,db=db)
        db.execute("INSERT OR REPLACE INTO contest_accounts VALUES(?,?,?)",(str(bot_id),str(user_id),value))
        db.execute("CREATE TABLE IF NOT EXISTS contest_rating_adjustments(bot_id TEXT,user_id TEXT,actor_id TEXT,before_rating INTEGER,after_rating INTEGER,created_at INTEGER)")
        db.execute("INSERT INTO contest_rating_adjustments VALUES(?,?,?,?,?,?)",(str(bot_id),str(user_id),str(actor_id),before,value,int(time.time())))
        return before,value


def reset_account_ratings(bot_id: str,value: int,*,actor_id: str) -> int:
    """Set all current accounts and the persistent default for future users."""
    if type(value) is not int or abs(value)>1000000:
        raise ContestError("Rating 填 -1000000 到 1000000 之间的整数。")
    from bot.services.submission import _load_stats
    users=set(_load_stats().get("users",{}))
    users.discard(str(bot_id))
    with connection() as db:
        users.update(row["user_id"] for row in db.execute("SELECT user_id FROM contest_accounts WHERE bot_id=? AND user_id!=?",(str(bot_id),str(bot_id))))
        db.execute("CREATE TABLE IF NOT EXISTS contest_rating_adjustments(bot_id TEXT,user_id TEXT,actor_id TEXT,before_rating INTEGER,after_rating INTEGER,created_at INTEGER)")
        for uid in sorted(users):
            old=db.execute("SELECT rating FROM contest_accounts WHERE bot_id=? AND user_id=?",(str(bot_id),uid)).fetchone()
            before=old["rating"] if old else initial_rating(bot_id,db=db)
            db.execute("INSERT OR REPLACE INTO contest_accounts VALUES(?,?,?)",(str(bot_id),uid,value))
            db.execute("INSERT INTO contest_rating_adjustments VALUES(?,?,?,?,?,?)",(str(bot_id),uid,str(actor_id),before,value,int(time.time())))
        db.execute("INSERT OR REPLACE INTO contest_rating_defaults VALUES(?,?,?,?)",(str(bot_id),value,str(actor_id),int(time.time())))
        db.execute("UPDATE contests SET initial_rating=? WHERE bot_id=? AND start_at>? AND status IN ('preparing','scheduled','failed')",(value,str(bot_id),int(time.time())))
    return len(users)
