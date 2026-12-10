"""Pure announcement scheduling; delivery acknowledgments live in SQLite."""
from __future__ import annotations

from bot.services.contest_config import format_time
from bot.services.contest_store import contest_id


def notice_text(record,kind: str) -> str:
    spec=record["spec"]
    headings={"created":"有新比赛了", "day":"距离开赛还有1天", "hour":"距离开赛还有1小时",
              "five":"距离开赛还有5分钟", "start":"开赛了"}
    title=headings[kind]
    lines=[f"{title}：{spec.name} · {contest_id(record['id'])}",
           f"北京时间 {format_time(spec.start_at)}，{spec.duration}min，{len(record['items']) or sum(spec.difficulty)}题。",
           f"每次未通过罚 {spec.penalty}min；最后 {min(spec.frozen,spec.duration)}min封榜。" if spec.frozen else f"每次未通过罚 {spec.penalty}min，不封榜。"]
    if kind=="start":
        lines += ["整合题面PDF上传到群文件 contest 文件夹。", "私聊 /cur A 看题，/submit A 思路 提交；有提交即参赛。",
                  "请勿在群里提交，第二次群内提交会被取消本场资格。"]
    else:
        lines.append("/contest list 看赛程；开赛后私聊提交即参赛。")
    lines.append(f"/rank {contest_id(record['id'])} 看榜。")
    return "\n".join(lines)


def due_notices(record,now: float) -> list[str]:
    if record["status"] in {"deleted","failed"} or now>=record["end_at"] or now<record["created_at"]:
        return []
    events=["created"]
    for kind,offset in (("day",86400),("hour",3600),("five",300)):
        due=record["start_at"]-offset
        # Do not backfill notices that precede creation or were missed offline.
        if record["created_at"]<=due<=now and now-due<60:
            events.append(kind)
    if record["official_order"] and now>=record["start_at"]:
        events.append("start")
    return events
