"""Persistent contest configuration, immutable official order and registrations."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import random
import re
import sqlite3
import time
import os

from bot.services.contest_config import ContestSpec, format_time, name_key, problem_label
from bot.services.paths import runtime_data_dir

CONTEST_DB_PATH = runtime_data_dir() / "contests/contests.sqlite3"
MIN_CONTEST_GAP_SECONDS = 30 * 60


class ContestError(ValueError):
    pass


@contextmanager
def connection():
    CONTEST_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(CONTEST_DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS contests(
            id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id TEXT NOT NULL,
            name_key TEXT NOT NULL, creator_id TEXT NOT NULL, spec TEXT NOT NULL,
            start_at INTEGER NOT NULL, end_at INTEGER NOT NULL,
            status TEXT NOT NULL, items TEXT NOT NULL DEFAULT '[]',
            official_order TEXT NOT NULL DEFAULT '[]', mapping_version TEXT NOT NULL DEFAULT '',
            start_notified INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS contest_names ON contests(name_key) WHERE status!='deleted';
        CREATE TABLE IF NOT EXISTS selections(
            bot_id TEXT NOT NULL, user_id TEXT NOT NULL, contest_id INTEGER NOT NULL,
            PRIMARY KEY(bot_id,user_id));
        CREATE TABLE IF NOT EXISTS registrations(
            contest_id INTEGER NOT NULL REFERENCES contests(id), user_id TEXT NOT NULL,
            joined_at INTEGER NOT NULL, pre_rating INTEGER, PRIMARY KEY(contest_id,user_id));
        CREATE TABLE IF NOT EXISTS contest_accounts(
            bot_id TEXT NOT NULL,user_id TEXT NOT NULL,rating INTEGER NOT NULL,
            PRIMARY KEY(bot_id,user_id));
        CREATE TABLE IF NOT EXISTS contest_rating_defaults(
            bot_id TEXT PRIMARY KEY,rating INTEGER NOT NULL,actor_id TEXT NOT NULL,updated_at INTEGER NOT NULL);
        """)
        if "pre_rating" not in {row["name"] for row in db.execute("PRAGMA table_info(registrations)")}:
            db.execute("ALTER TABLE registrations ADD COLUMN pre_rating INTEGER")
        if "initial_rating" not in {row["name"] for row in db.execute("PRAGMA table_info(contests)")}:
            db.execute("ALTER TABLE contests ADD COLUMN initial_rating INTEGER NOT NULL DEFAULT 1500")
        if "maintenance_done" not in {row["name"] for row in db.execute("PRAGMA table_info(contests)")}:
            db.execute("ALTER TABLE contests ADD COLUMN maintenance_done INTEGER NOT NULL DEFAULT 0")
        for column,default in (("cancel_notice_pending",0),("preparation_attempt",1)):
            if column not in {row["name"] for row in db.execute("PRAGMA table_info(contests)")}:
                db.execute(f"ALTER TABLE contests ADD COLUMN {column} INTEGER NOT NULL DEFAULT {default}")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(contests)")}
        if "public_id" not in columns:
            db.execute("ALTER TABLE contests ADD COLUMN public_id INTEGER")
        if "deleted_at" not in columns:
            db.execute("ALTER TABLE contests ADD COLUMN deleted_at INTEGER NOT NULL DEFAULT 0")
        db.execute("UPDATE contests SET public_id=id WHERE public_id IS NULL")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS contest_public_ids ON contests(bot_id,public_id) WHERE status!='deleted'")
        db.commit()
        db.executescript("""
        CREATE TABLE IF NOT EXISTS contest_rating_snapshots(
            contest_id INTEGER,user_id TEXT,rating INTEGER NOT NULL,PRIMARY KEY(contest_id,user_id));
        CREATE TABLE IF NOT EXISTS contest_display_names(
            contest_id INTEGER,user_id TEXT,name TEXT NOT NULL,PRIMARY KEY(contest_id,user_id));
        CREATE TABLE IF NOT EXISTS contest_dq(
            contest_id INTEGER,user_id TEXT,created_at INTEGER NOT NULL,PRIMARY KEY(contest_id,user_id));
        CREATE TABLE IF NOT EXISTS contest_group_submissions(
            contest_id INTEGER,user_id TEXT,group_id TEXT,message_id TEXT,created_at INTEGER NOT NULL,
            PRIMARY KEY(contest_id,user_id,group_id,message_id));
        """)
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def contest_id(value: int | dict) -> str:
    number = value.get("public_id", value["id"]) if isinstance(value, dict) else value
    return f"C{number:06d}"


def contest_code(cid: int) -> str:
    with connection() as db:
        return contest_id(_get(db, cid, include_deleted=True))


def resolve_id(text: str, *, bot_id: str, include_deleted: bool = False) -> int:
    if include_deleted and re.fullmatch(r"[Rr][1-9][0-9]*",text.strip()):
        with connection() as db:
            return _get(db,int(text.strip()[1:]),str(bot_id),include_deleted=True)["id"]
    number = parse_id(text)
    with connection() as db:
        row = db.execute("SELECT id FROM contests WHERE bot_id=? AND public_id=? AND status!='deleted'", (str(bot_id), number)).fetchone()
        if row is None and include_deleted:
            row = db.execute("SELECT id FROM contests WHERE bot_id=? AND public_id=? ORDER BY id DESC LIMIT 1", (str(bot_id), number)).fetchone()
        if row is None:
            raise ContestError("没找到这场比赛。")
        return row["id"]


def deletion_target(text: str, *, bot_id: str, user_id: str, message_id: str) -> int:
    """A redelivered delete command must not delete a newly reused public ID."""
    number=parse_id(text)
    with connection() as db:
        db.execute("CREATE TABLE IF NOT EXISTS contest_delete_commands(bot_id TEXT,user_id TEXT,message_id TEXT,contest_id INTEGER,PRIMARY KEY(bot_id,user_id,message_id))")
        previous=db.execute("SELECT contest_id FROM contest_delete_commands WHERE bot_id=? AND user_id=? AND message_id=?",(str(bot_id),str(user_id),str(message_id))).fetchone()
        if previous: return previous["contest_id"]
        row=db.execute("SELECT id FROM contests WHERE bot_id=? AND public_id=? ORDER BY CASE WHEN status='deleted' THEN 1 ELSE 0 END,id DESC LIMIT 1",(str(bot_id),number)).fetchone()
        if row is None: raise ContestError("没找到这场比赛。")
        db.execute("INSERT INTO contest_delete_commands VALUES(?,?,?,?)",(str(bot_id),str(user_id),str(message_id),row["id"]))
        return row["id"]


def parse_id(text: str) -> int:
    if not re.fullmatch(r"[Cc]?[1-9]\d*|[Cc]0*[1-9]\d*", text.strip()):
        raise ContestError("比赛 ID 不对，例如 C000001。")
    return int(text.strip().lstrip("Cc"))


def _record(row,*,include_deleted: bool=False):
    if row is None or (row["status"] == "deleted" and not include_deleted):
        raise ContestError("没找到这场比赛。")
    value = dict(row)
    value["spec"] = ContestSpec.from_json(value["spec"])
    value["items"] = json.loads(value["items"])
    value["official_order"] = json.loads(value["official_order"])
    return value


def _get(db, cid: int, bot_id: str | None = None,*,include_deleted: bool=False):
    row = db.execute("SELECT * FROM contests WHERE id=?", (cid,)).fetchone()
    record = _record(row,include_deleted=include_deleted)
    if bot_id is not None and record["bot_id"] != str(bot_id):
        raise ContestError("这场比赛不属于当前机器人。")
    return record


def get_contest(cid: int, *, bot_id: str | None = None,include_deleted: bool=False):
    with connection() as db:
        return _get(db, cid, bot_id,include_deleted=include_deleted)


def create_contest(spec: ContestSpec, *, bot_id: str, creator_id: str, now: int | None = None):
    now = int(time.time()) if now is None else now
    if spec.start_at <= now:
        raise ContestError("开始时间已经到了，换个将来的时间。")
    with connection() as db:
        if db.execute("SELECT 1 FROM contests WHERE name_key=? AND status!='deleted'",(name_key(spec.name),)).fetchone():
            raise ContestError("这个比赛名已经用过了，换个名字，或者先删除旧比赛。")
        overlap=db.execute("SELECT id,public_id FROM contests WHERE bot_id=? AND status!='deleted' AND start_at<? AND end_at>?",
                           (str(bot_id),spec.end_at+MIN_CONTEST_GAP_SECONDS,spec.start_at-MIN_CONTEST_GAP_SECONDS)).fetchone()
        if overlap:
            raise ContestError(f"和 {contest_id(overlap['public_id'])} 的答题时间重叠或间隔不足30分钟，两场之间至少留30分钟。")
        occupied = {row[0] for row in db.execute("SELECT public_id FROM contests WHERE bot_id=? AND status!='deleted'", (str(bot_id),))}
        public_id = 1
        while public_id in occupied:
            public_id += 1
        try:
            cursor = db.execute("""INSERT INTO contests
                (bot_id,name_key,creator_id,spec,start_at,end_at,status,created_at)
                VALUES (?,?,?,?,?,?,'preparing',?)""",
                (str(bot_id), name_key(spec.name), str(creator_id), spec.to_json(), spec.start_at, spec.end_at, now))
        except sqlite3.IntegrityError as exc:
            raise ContestError("这个比赛名已经用过了，换个名字，或者先删除旧比赛。") from exc
        cid = cursor.lastrowid
        db.execute("UPDATE contests SET initial_rating=?,public_id=? WHERE id=?",(initial_rating(bot_id,db=db),public_id,cid))
        db.execute("INSERT OR REPLACE INTO selections VALUES(?,?,?)", (str(bot_id), str(creator_id), cid))
        return _get(db, cid)


def select_contest(cid: int, *, bot_id: str, user_id: str):
    with connection() as db:
        record = _get(db, cid, bot_id)
        db.execute("INSERT OR REPLACE INTO selections VALUES(?,?,?)", (str(bot_id), str(user_id), cid))
        return record


def selected_contest(*, bot_id: str, user_id: str):
    with connection() as db:
        row = db.execute("SELECT contest_id FROM selections WHERE bot_id=? AND user_id=?",
                         (str(bot_id), str(user_id))).fetchone()
        if row is None:
            raise ContestError("先用 /contest 比赛ID 选中要改的比赛。")
        return _get(db, row["contest_id"], bot_id)


def save_prepared(cid: int, items: list[dict], mapping_version: str):
    with connection() as db:
        record = _get(db, cid)
        if record["status"] != "preparing" or time.time() >= record["start_at"]:
            raise ContestError("比赛已删除、已开始或开始时间已过，不能覆盖题单。")
        db.execute("UPDATE contests SET items=?,mapping_version=?,status='scheduled' WHERE id=?",
                   (json.dumps(items, ensure_ascii=False), mapping_version, cid))
        return _get(db, cid)


def preparation_failed(cid: int):
    with connection() as db:
        db.execute("UPDATE contests SET status='failed' WHERE id=? AND status='preparing'", (cid,))


def retry_preparation(cid: int, *, bot_id: str):
    with connection() as db:
        record = _get(db, cid, bot_id)
        if record["status"] != "failed" or time.time() >= record["start_at"]:
            raise ContestError("只有尚未开赛、准备失败的比赛能重试。")
        db.execute("UPDATE contests SET status='preparing',preparation_attempt=preparation_attempt+1 WHERE id=?", (cid,))
        return _get(db, cid)


def replace_items(cid: int, items: list[dict], *, bot_id: str):
    if not 1 <= len(items) <= 52:
        raise ContestError("一场比赛保留 1–52 道题。")
    keys = [item["uid"] for item in items]
    if len(set(keys)) != len(keys):
        raise ContestError("这道题已经在题单里了。")
    with connection() as db:
        record = _get(db, cid, bot_id)
        if record["status"] != "scheduled" or time.time() >= record["start_at"]:
            raise ContestError("比赛已经开始、已经结束或尚未准备好，不能修改。")
        db.execute("UPDATE contests SET items=? WHERE id=?", (json.dumps(items, ensure_ascii=False), cid))
        return _get(db, cid)


def delete_contest(cid: int, *, bot_id: str):
    with connection() as db:
        _get(db, cid, bot_id,include_deleted=True)
        db.execute("UPDATE contests SET status='deleted',deleted_at=CASE WHEN deleted_at=0 THEN ? ELSE deleted_at END,cancel_notice_pending=1,maintenance_done=0 WHERE id=?", (int(time.time()),cid,))
        db.execute("DELETE FROM selections WHERE contest_id=?", (cid,))
        _clear_submission_bodies(db,cid)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contest_public_messages'").fetchone():
            db.execute("DELETE FROM contest_public_messages WHERE contest_id=? AND event!='notice:cancelled'",(cid,))
        return _get(db,cid,bot_id,include_deleted=True)


def start_due_contests(*, now: int | None = None, rng=None):
    now = int(time.time()) if now is None else now
    rng = rng or random.SystemRandom()
    changed = []
    with connection() as db:
        rows = db.execute("SELECT * FROM contests WHERE status='scheduled' AND start_at<=?", (now,)).fetchall()
        for row in rows:
            record = _record(row)
            order = [item["uid"] for item in record["items"]]
            rng.shuffle(order)
            state = "ended" if now >= record["end_at"] else "running"
            db.execute("UPDATE contests SET official_order=?,status=? WHERE id=?",
                       (json.dumps(order), state, record["id"]))
            db.execute("INSERT OR IGNORE INTO contest_rating_snapshots SELECT ?,user_id,rating FROM contest_accounts WHERE bot_id=?",
                       (record["id"],record["bot_id"]))
            db.execute("""UPDATE registrations SET pre_rating=COALESCE(
                (SELECT rating FROM contest_rating_snapshots WHERE contest_id=? AND user_id=registrations.user_id),?)
                WHERE contest_id=?""", (record["id"],record["initial_rating"],record["id"]))
            changed.append(record["id"])
        db.execute("UPDATE contests SET status='ended' WHERE status='running' AND end_at<=?", (now,))
    return changed


def unnotified_started(bot_id: str):
    with connection() as db:
        return [_record(row) for row in db.execute(
            "SELECT * FROM contests WHERE bot_id=? AND start_notified=0 AND official_order!='[]' AND status!='deleted'",
            (str(bot_id),)).fetchall()]


def mark_start_notified(cid: int):
    with connection() as db:
        db.execute("UPDATE contests SET start_notified=1 WHERE id=?", (cid,))


def recover_preparations():
    if CONTEST_DB_PATH.exists():
        with connection() as db:
            db.execute("UPDATE contests SET status='failed' WHERE status='preparing'")


def register(cid: int, *, bot_id: str, user_id: str):
    with connection() as db:
        record = _get(db, cid, bot_id)
        if record["status"] != "scheduled" or time.time() >= record["start_at"]:
            raise ContestError("这场比赛已经开始或尚未准备好，暂时不能报名。")
        inserted = db.execute("INSERT OR IGNORE INTO registrations(contest_id,user_id,joined_at) VALUES(?,?,?)",
                              (cid, str(user_id), int(time.time()))).rowcount > 0
        return record, inserted


def is_registered(cid: int, user_id: str) -> bool:
    with connection() as db:
        return db.execute("SELECT 1 FROM registrations WHERE contest_id=? AND user_id=?",
                          (cid, str(user_id))).fetchone() is not None


def ordered_items(record, *, official: bool = False):
    if official:
        by_uid = {item["uid"]: item for item in record["items"]}
        return [by_uid[uid] for uid in record["official_order"] if uid in by_uid]
    return sorted(record["items"], key=lambda item: (item["rating"], item["uid"]))


def admin_text(record, *, official: bool = False) -> str:
    spec = record["spec"]
    lines = [f"{spec.name} · {contest_id(record)}",
             "状态："+{"preparing":"准备中","scheduled":"待开赛","running":"进行中","ended":"已结束","failed":"准备失败"}.get(record["status"],record["status"]),
             f"北京时间 {format_time(spec.start_at)} 开始，{spec.duration} 分钟，每次未通过罚 {spec.penalty} 分钟。",
             f"最后 {min(spec.frozen,spec.duration)} 分钟封榜。" if spec.frozen else "不封榜。",
             "正式题目顺序：" if official else "管理员题单（按 AQ 难度排序）："]
    for index, item in enumerate(ordered_items(record, official=official), 1):
        label=problem_label(index)+". " if official else f"{index}. "
        lines.append(f"{label}{item['canonical']}  {item['url']}  难度 AQ {item['rating']}")
    return "\n".join(lines)


def remember_private_route(bot_id: str,user_id: str,group_id):
    if group_id is not None:
        try:
            group_id=int(group_id)
        except (ValueError,TypeError):
            group_id=None
        if group_id is not None and group_id<=0:
            group_id=None
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS private_routes(
            bot_id TEXT,user_id TEXT,group_id INTEGER,PRIMARY KEY(bot_id,user_id))""")
        db.execute("INSERT OR REPLACE INTO private_routes VALUES(?,?,?)",(bot_id,user_id,group_id))


def private_group(bot_id: str,user_id: str):
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS private_routes(
            bot_id TEXT,user_id TEXT,group_id INTEGER,PRIMARY KEY(bot_id,user_id))""")
        row=db.execute("SELECT group_id FROM private_routes WHERE bot_id=? AND user_id=?",(bot_id,user_id)).fetchone()
        return row["group_id"] if row else None


def initial_rating(bot_id: str | None = None, *, db=None) -> int:
    if bot_id is not None:
        if db is None:
            with connection() as current:
                return initial_rating(bot_id,db=current)
        row=db.execute("SELECT rating FROM contest_rating_defaults WHERE bot_id=?",(str(bot_id),)).fetchone()
        if row is not None:
            return int(row['rating'])
    try:
        value=int(os.getenv("AQ_INITIAL_RATING","500"))
        return value if abs(value)<=1000000 else 500
    except ValueError:
        return 500


def active_contest(bot_id: str, *, now: int|None=None):
    now=int(time.time()) if now is None else now
    start_due_contests(now=now)
    with connection() as db:
        rows=db.execute("SELECT * FROM contests WHERE bot_id=? AND status='running' AND start_at<=? AND end_at>? ORDER BY start_at,id",
                        (str(bot_id),now,now)).fetchall()
        if not rows:
            raise ContestError("现在没有正在进行的比赛。")
        if len(rows)>1:
            raise ContestError("旧比赛的时段重叠了，请超管先删除多余比赛。")
        return _record(rows[0])


def bot_contests(bot_id: str):
    with connection() as db:
        return [_record(row) for row in db.execute("SELECT * FROM contests WHERE bot_id=? AND status!='deleted' ORDER BY start_at,id",(str(bot_id),))]


def pending_contests(bot_id: str):
    with connection() as db:
        return [_record(row,include_deleted=True) for row in db.execute("SELECT * FROM contests WHERE bot_id=? AND (status!='deleted' OR cancel_notice_pending=1) AND maintenance_done=0 ORDER BY start_at,id",(str(bot_id),))]


def mark_maintenance_done(cid: int):
    with connection() as db:
        db.execute("UPDATE contests SET maintenance_done=1,cancel_notice_pending=0 WHERE id=?",(cid,))


def upcoming_text(bot_id: str,*,now: int|None=None,include_ended: bool=False) -> str:
    now=int(time.time()) if now is None else now
    rows=[row for row in bot_contests(bot_id) if include_ended or row["start_at"]>now]
    lines=["全部比赛（北京时间）：" if include_ended else "接下来的比赛（北京时间）："]
    for row in rows:
        spec=row["spec"]
        state=" · "+{"scheduled":"待开赛","failed":"准备失败","preparing":"组题中","running":"进行中","ended":"已结束"}.get(row["status"],row["status"])
        lines.append(f"{contest_id(row)} · {spec.name}\n{format_time(spec.start_at)} · {spec.duration}min · {len(row['items']) or sum(spec.difficulty)}题{state}")
    return "\n".join(lines) if rows else ("暂时没有比赛。" if include_ended else "暂时没有接下来的比赛。")


def disqualified(db,cid: int,uid: str) -> bool:
    return db.execute("SELECT 1 FROM contest_dq WHERE contest_id=? AND user_id=?",(cid,str(uid))).fetchone() is not None


def group_submission(cid: int,*,bot_id: str,user_id: str,group_id: str,message_id: str,received_at: int):
    """Deduplicate bridge events and count group submissions across all groups."""
    with connection() as db:
        record=_get(db,cid,bot_id)
        if record["status"]!="running" or not record["start_at"]<=received_at<record["end_at"]:
            raise ContestError("现在不在这场比赛的提交时间内。")
        inserted=db.execute("INSERT OR IGNORE INTO contest_group_submissions VALUES(?,?,?,?,?)",
            (cid,str(user_id),str(group_id),str(message_id),received_at)).rowcount>0
        count=db.execute("SELECT count(*) FROM contest_group_submissions WHERE contest_id=? AND user_id=?",(cid,str(user_id))).fetchone()[0]
        if count>=2:
            db.execute("INSERT OR IGNORE INTO contest_dq VALUES(?,?,?)",(cid,str(user_id),received_at))
            _clear_submission_bodies(db,cid,str(user_id))
        return count,inserted


def _clear_submission_bodies(db,cid: int,uid: str|None=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contest_submissions'").fetchone():
        return
    if uid is None:
        db.execute("UPDATE contest_submissions SET solution='' WHERE contest_id=?",(cid,))
        db.execute("UPDATE contest_submissions SET verdict='CANCELLED' WHERE contest_id=? AND verdict IN ('PENDING','UNCERTAIN')",(cid,))
    else:
        db.execute("UPDATE contest_submissions SET solution='' WHERE contest_id=? AND user_id=?",(cid,uid))
        db.execute("UPDATE contest_submissions SET verdict='CANCELLED' WHERE contest_id=? AND user_id=? AND verdict IN ('PENDING','UNCERTAIN')",(cid,uid))
