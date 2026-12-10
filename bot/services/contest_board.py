"""ACM standings, a durable bottom-up resolver, and publication gates."""
from __future__ import annotations

from collections import defaultdict
import json
import time

from bot.services import contest_play as play
from bot.services import contest_store as store
from bot.services.contest_config import problem_label


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS contest_rollouts(
        contest_id INTEGER PRIMARY KEY,revealed TEXT NOT NULL DEFAULT '[]',
        cursor INTEGER NOT NULL DEFAULT 0,pending TEXT,next_at REAL NOT NULL DEFAULT 0,
        complete INTEGER NOT NULL DEFAULT 0,published INTEGER NOT NULL DEFAULT 0)""")


def is_published(db,cid: int) -> bool:
    _schema(db)
    row=db.execute("SELECT published FROM contest_rollouts WHERE contest_id=?",(cid,)).fetchone()
    return bool(row and row["published"])


def _cell(record,rows):
    wrong=0
    pending=0
    accepted=None
    for row in rows:
        if row["verdict"]=="ACCEPTED":
            accepted=row
            break
        if row["verdict"] in {"WRONG_ANSWER","INCOMPLETE"}:
            wrong+=1
        elif row["verdict"] in {"PENDING","UNCERTAIN"}:
            pending+=1
    elapsed=(accepted["received_at"]-record["start_at"])//60 if accepted else None
    return {"accepted":bool(accepted),"wrong":wrong,"elapsed":elapsed,
            "penalty":elapsed+wrong*record["spec"].penalty if accepted else 0,
            "pending":pending,"submissions":len(rows),"hidden":False,
            "accepted_at":accepted["received_at"]-record["start_at"] if accepted else None}


def _board(db,record,*,now: float,final: bool=False,revealed=None):
    play._schema(db)
    _schema(db)
    cid=record["id"]
    state=db.execute("SELECT * FROM contest_rollouts WHERE contest_id=?",(cid,)).fetchone()
    if revealed is None:
        revealed={tuple(pair) for pair in json.loads(state["revealed"])} if state else set()
    published=bool(state and state["published"])
    frozen=bool(record["spec"].frozen and now>=record["spec"].freeze_at and not final and not published and not(state and state["complete"]))
    grouped=defaultdict(list)
    for row in db.execute("SELECT * FROM contest_submissions WHERE contest_id=? AND received_at>=? AND received_at<? AND verdict!='CANCELLED' ORDER BY received_at,id",
                          (cid,record["start_at"],min(record["end_at"],int(now)+1))):
        grouped[(row["user_id"],row["problem_uid"])].append(row)
    names={row["user_id"]:row["name"] for row in db.execute("SELECT * FROM contest_display_names WHERE contest_id=?",(cid,))}
    items=store.ordered_items(record,official=True)
    output=[]
    for entrant in play.entry_rows(db,cid):
        uid=entrant["user_id"]
        cells=[]
        for item in items:
            rows=grouped[(uid,item["uid"])]
            hide=frozen and (uid,item["uid"]) not in revealed
            visible=[row for row in rows if row["received_at"]<record["spec"].freeze_at] if hide else rows
            cell=_cell(record,visible)
            if hide and not cell["accepted"]:
                hidden=sum(row["received_at"]>=record["spec"].freeze_at for row in rows)
                if hidden:
                    cell.update(hidden=True,pending=cell["pending"]+hidden)
            cells.append(cell)
        output.append({"user_id":uid,"name":names.get(uid,uid),"cells":cells,
                       "solved":sum(cell["accepted"] for cell in cells),
                       "penalty":sum(cell["penalty"] for cell in cells),
                       "last_accepted":max((cell["accepted_at"] for cell in cells if cell["accepted"]),default=0)})
    output.sort(key=lambda row:(-row["solved"],row["penalty"],row["last_accepted"],row["user_id"]))
    previous=None
    for index,row in enumerate(output,1):
        score=(row["solved"],row["penalty"],row["last_accepted"])
        row["rank"]=previous[1] if previous and previous[0]==score else index
        previous=(score,row["rank"])
    return output,frozen


def standings(cid: int,*,bot_id: str|None=None,now: float|None=None,final: bool=False):
    now=time.time() if now is None else now
    with store.connection() as db:
        return _board(db,store._get(db,cid,bot_id),now=now,final=final)


def cell_text(cell) -> str:
    if cell["accepted"]:
        return f"+{cell['wrong']}"+f"/{cell['elapsed']}"
    parts=[]
    if cell["wrong"]:
        parts.append(f"-{cell['wrong']}")
    if cell["pending"]:
        parts.append(f"?{cell['pending']}")
    return " ".join(parts) or "·"


def rank_text(cid: int,*,bot_id: str|None=None,now: float|None=None,final: bool=False) -> str:
    now=time.time() if now is None else now
    with store.connection() as db:
        record=store._get(db,cid,bot_id)
        rows,frozen=_board(db,record,now=now,final=final)
        published=is_published(db,cid)
        state=db.execute("SELECT complete FROM contest_rollouts WHERE contest_id=?",(cid,)).fetchone()
        resolved=bool(state and state["complete"])
    title="最终榜" if final or published or resolved else "封榜中" if frozen else "实时榜"
    lines=[f"{record['spec'].name} · {store.contest_id(record)} · {title}"]
    if not rows:
        lines.append("还没有提交记录。")
    for row in rows:
        lines.append(f"{row['rank']}. {row['name']}（{row['user_id']}） · {row['solved']}题 · {row['penalty']}min")
        lines.append("  "+"  ".join(f"{problem_label(i)}:{cell_text(cell)}" for i,cell in enumerate(row["cells"],1)))
    return "\n".join(lines)


def next_roll_event(cid: int,*,now: float|None=None):
    """Resolve one lowest-standing participant/problem at a time, durably."""
    now=time.time() if now is None else now
    if not play.ready_for_publication(cid):
        return None
    with store.connection() as db:
        _schema(db)
        record=store._get(db,cid)
        db.execute("INSERT OR IGNORE INTO contest_rollouts(contest_id) VALUES(?)",(cid,))
        state=db.execute("SELECT * FROM contest_rollouts WHERE contest_id=?",(cid,)).fetchone()
        if state["complete"] or state["published"]:
            return None
        if state["pending"]:
            return json.loads(state["pending"])
        if now<state["next_at"]:
            return None
        revealed={tuple(pair) for pair in json.loads(state["revealed"])}
        rows,_=_board(db,record,now=now,revealed=revealed)
        candidate=None
        for row in reversed(rows):
            for index,cell in enumerate(row["cells"]):
                if cell["hidden"]:
                    candidate=(row,index)
                    break
            if candidate:
                break
        if candidate is None:
            db.execute("UPDATE contest_rollouts SET complete=1 WHERE contest_id=?",(cid,))
            return None
        before,index=candidate
        problem=store.ordered_items(record,official=True)[index]
        pair=(before["user_id"],problem["uid"])
        after_rows,_=_board(db,record,now=now,revealed=revealed|{pair})
        after=next(row for row in after_rows if row["user_id"]==before["user_id"])
        cell=after["cells"][index]
        label=problem_label(index+1)
        if cell["accepted"]:
            mark=f"+{cell['wrong']}"
            text=f"{before['name']} {cell['elapsed']}min 通过了{label}题（{mark}），名次 {before['rank']}→{after['rank']}。"
        else:
            text=f"{before['name']} 的{label}题 {cell['wrong']} 次未通过，名次 {before['rank']}→{after['rank']}。"
        event={"number":state["cursor"],"pair":list(pair),"text":text}
        db.execute("UPDATE contest_rollouts SET pending=? WHERE contest_id=?",(json.dumps(event,ensure_ascii=False),cid))
        return event


def acknowledge_roll_event(cid: int,number: int,*,now: float|None=None):
    now=time.time() if now is None else now
    with store.connection() as db:
        _schema(db)
        state=db.execute("SELECT * FROM contest_rollouts WHERE contest_id=?",(cid,)).fetchone()
        if state is None or state["cursor"]!=number or not state["pending"]:
            return
        event=json.loads(state["pending"])
        revealed=json.loads(state["revealed"])
        if event["pair"] not in revealed:
            revealed.append(event["pair"])
        db.execute("UPDATE contest_rollouts SET revealed=?,cursor=cursor+1,pending=NULL,next_at=? WHERE contest_id=?",
                   (json.dumps(revealed),now+5,cid))


def roll_complete(cid: int) -> bool:
    with store.connection() as db:
        _schema(db)
        state=db.execute("SELECT complete FROM contest_rollouts WHERE contest_id=?",(cid,)).fetchone()
        return bool(state and state["complete"])


def mark_published(cid: int):
    if not play.ready_for_publication(cid):
        raise store.ContestError("还有提交没判定，不能解封结算。")
    with store.connection() as db:
        _schema(db)
        state=db.execute("SELECT complete FROM contest_rollouts WHERE contest_id=?",(cid,)).fetchone()
        if state is None or not state["complete"]:
            raise store.ContestError("滚榜还没完成。")
        db.execute("UPDATE contest_rollouts SET published=1 WHERE contest_id=?",(cid,))


def problems_text(record) -> str:
    lines=[f"{record['spec'].name} · 原题公开："]
    for i,item in enumerate(store.ordered_items(record,official=True),1):
        lines.append(f"{problem_label(i)}. {item['canonical']}  AQ {item['rating']}\n{item['url']}")
    return "\n".join(lines)


def rating_text(bot_id: str,user_id: str) -> str:
    from bot.services.aq_rating import map_source_rating
    value=play.account_rating(bot_id,user_id)
    equivalents=[]
    for source in ("cf","at"):
        low,high=0,5000
        while low<high:
            mid=(low+high)//2
            if map_source_rating(source,mid)<value:
                low=mid+1
            else:
                high=mid
        equivalents.append(f"{source.upper()}≈{low}")
    return f"AQ Rating {value}\n题目刻度粗略对照：{'，'.join(equivalents)}。"
