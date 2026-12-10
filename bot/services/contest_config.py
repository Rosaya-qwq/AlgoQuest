"""Contest command parsing and defaults; all scheduling uses Beijing time."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
import re
import shlex
import string
import unicodedata

from bot.services.branding import env_text

BEIJING = timezone(timedelta(hours=8))
DIFFICULTY_KEYS = ("check-in", "easy", "medium", "hard", "impossible")
DEFAULT_EXAMPLE = "/contest name:蓝毛杯#0 times:YYYY/MM/DD,HH:MM duration:60 penalty:5 difficulty:[1,1,1,1,1] frozen:15"
PROBLEM_LABELS = string.ascii_uppercase + string.ascii_lowercase


@dataclass(frozen=True)
class ContestSpec:
    name: str
    start_at: int
    duration: int = 60
    penalty: int = 5
    difficulty: tuple[int, ...] = (1, 1, 1, 1, 1)
    frozen: int = 15

    @property
    def end_at(self) -> int:
        return self.start_at + self.duration * 60

    @property
    def freeze_at(self) -> int:
        return self.end_at - min(self.frozen,self.duration) * 60

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str):
        raw = json.loads(text)
        raw["difficulty"] = tuple(raw["difficulty"])
        return cls(**raw)


def name_key(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def parse_contest_spec(text: str, *, now: float | None = None) -> ContestSpec:
    fields: dict[str, str] = {}
    current = None
    try:
        tokens = shlex.split(text, comments=False)
    except ValueError as exc:
        raise ValueError("引号没配好，看看比赛名两边的引号。") from exc
    for token in tokens:
        match = re.fullmatch(r"([A-Za-z_]\w*):(.*)", token, re.DOTALL)
        if match:
            key, value = match.groups()
            key = key.lower()
            if key not in {"name", "times", "duration", "penalty", "difficulty", "frozen"}:
                raise ValueError(f"不认识参数 {key}，发 /contest help 看一下。")
            if key in fields:
                raise ValueError(f"{key} 写了两次。")
            fields[key], current = value, key
        elif current:
            fields[current] += " " + token
        else:
            raise ValueError("参数按 name:内容 这样的格式写，发 /contest help 看例子。")
    if not {"name", "times", "difficulty"} <= fields.keys():
        raise ValueError("name、times、difficulty 要填，duration 和 penalty 可以省略。")
    name = fields["name"].strip()
    if not name or len(name) > 80 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise ValueError("比赛名写 1–80 个字，别带换行或控制字符。")
    if not re.fullmatch(r"\d{4}/\d{2}/\d{2},\d{2}:\d{2}", fields["times"]):
        raise ValueError("times 写成 YYYY/MM/DD,HH:MM，按北京时间。")
    try:
        start = datetime.strptime(fields["times"], "%Y/%m/%d,%H:%M").replace(tzinfo=BEIJING)
    except ValueError as exc:
        raise ValueError("开始日期或时间不对。") from exc
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    if start.timestamp() <= now:
        raise ValueError("开始时间要晚于现在。")
    for key in ("duration", "penalty", "frozen"):
        if key in fields and not re.fullmatch(r"\d+", fields[key]):
            raise ValueError(f"{key} 写整数，单位分钟。")
    duration, penalty = int(fields.get("duration", "60")), int(fields.get("penalty", "5"))
    if not 1 <= duration <= 10080 or not 0 <= penalty <= 10080:
        raise ValueError("duration 为 1–10080 分钟，penalty 为 0–10080 分钟。")
    frozen=int(fields.get("frozen",str(min(15,duration))))
    if not 0<=frozen<=duration:
        raise ValueError("frozen 为 0 到比赛时长的整数分钟，0 表示不封榜。")
    try:
        counts = json.loads(fields["difficulty"])
    except (ValueError, TypeError) as exc:
        raise ValueError("difficulty 写成 [1,1,1,1,1]，依次是五档题数。") from exc
    if (not isinstance(counts, list) or len(counts) != 5
            or any(type(value) is not int or value < 0 for value in counts)
            or not 1 <= sum(counts) <= len(PROBLEM_LABELS)):
        raise ValueError("difficulty 要有五个非负整数，总题数为 1–52。")
    return ContestSpec(name, int(start.timestamp()), duration, penalty, tuple(counts),frozen)


def problem_label(index: int) -> str:
    if not 1<=index<=len(PROBLEM_LABELS):
        raise ValueError("题目序号超出 A-Z、a-z 范围。")
    return PROBLEM_LABELS[index-1]


def problem_index(label: str) -> int:
    if len(label)!=1 or label not in PROBLEM_LABELS:
        raise ValueError("题目标号使用 A-Z、a-z，区分大小写。")
    return PROBLEM_LABELS.index(label)+1


def format_time(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, BEIJING).strftime("%Y/%m/%d %H:%M")


def contest_help() -> str:
    example = env_text("ALGOQUEST_CONTEST_HELP_EXAMPLE", DEFAULT_EXAMPLE)
    return (
        "建赛要由超管私聊我发。\n"
        "name:比赛名 times:YYYY/MM/DD,HH:MM difficulty:[1,1,1,1,1]\n"
        "duration:分钟，默认60；penalty:分钟，默认5，可以设0。\n"
        "frozen:最后几分钟封榜，默认15（短赛取时长），0不封榜。\n"
        "五档依次为签到、简单、中等、困难、地狱；CF/AT 按 AQ 难度随机混选。\n"
        "时间按北京时间；同名不能重建，上场结束到下场开始至少间隔30分钟。\n"
        "/contest list 看接下来的比赛；/contest list all 超管看全部未删除比赛；开赛后私聊 /current A、/submit A 思路，提交即参赛。\n"
        "/ranklist 比赛ID 或 /ranklist 比赛ID 看ACM榜；/rating 看自己的AQ分数。\n\n"
        "配置例子（把日期改成将来的时间）：\n" + example +
        "\n\n/contest 比赛ID - 查看并选中比赛\n"
        "/contest + CF1A / /contest - ARC_001B - 修改选中的比赛题目\n"
        "/contest delete 比赛ID - 删除比赛和PDF，回收ID，已结算Rating保留\n"
        "/contest skip-group 比赛ID 群号 - 暂停该群本场通知/PDF\n"
        "/contest resume-group 比赛ID 群号 - 恢复发送，不重放已滚过的内容\n"
        "/set rating all [统一值] - 统一重置已知用户Rating，默认初始分\n"
        "管理员题单按难度排序，开赛时另发随机后的正式顺序。开赛后不能修改。"
    )
