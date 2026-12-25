from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Any, Literal

from nonebot.adapters.onebot.v11 import Event, GroupMessageEvent
from nonebot.log import logger

from bot.services.paths import runtime_data_dir


GROUP_CONFIG_PATH = runtime_data_dir() / "group_config/groups.json"
PRIVATE_CONFIG_PATH = runtime_data_dir() / "group_config/private.json"

RankMode = Literal["self", "all"]


@dataclass(frozen=True)
class GroupConfig:
    algo_enabled: bool = False
    rank_mode: RankMode = "self"
    giveup_count: int = 2
    emoji_enabled: bool = False
    mines_enabled: bool = False
    search_enabled: bool = False


@dataclass(frozen=True)
class InitConfigArgs:
    algo_enabled: bool
    rank_mode: RankMode
    giveup_count: int
    emoji_enabled: bool
    mines_enabled: bool
    search_enabled: bool


DEFAULT_GROUP_CONFIG = GroupConfig()
DEFAULT_PRIVATE_CONFIG = GroupConfig(giveup_count=1)


def group_id_from_event(event: Event) -> str | None:
    if isinstance(event, GroupMessageEvent):
        return str(event.group_id)
    group_id = getattr(event, "group_id", None)
    return str(group_id) if group_id is not None else None


def get_group_config(group_id: str | int | None) -> GroupConfig:
    if group_id is None:
        return DEFAULT_GROUP_CONFIG
    data = _load_group_configs()
    raw = data.get(str(group_id), {})
    return _normalize_group_config(raw)


def algo_group_ids() -> list[str]:
    return sorted((gid for gid,raw in _load_group_configs().items()
                   if str(gid).isdecimal() and int(gid)>0 and _normalize_group_config(raw).algo_enabled),key=int)


def group_config_exists(group_id: str | int | None) -> bool:
    if group_id is None:
        return False
    return str(group_id) in _load_group_configs()


def group_bot_enabled(group_id: str | int | None) -> bool:
    if not group_config_exists(group_id):
        return False
    config = get_group_config(group_id)
    return config.algo_enabled or config.emoji_enabled or config.mines_enabled or config.search_enabled


def set_group_config(group_id: str | int, config: GroupConfig) -> None:
    data = _load_group_configs()
    data[str(group_id)] = asdict(config)
    _save_group_configs(data)


def private_user_from_event(event: Event) -> str | None:
    if group_id_from_event(event) is not None or getattr(event, "message_type", None) != "private":
        return None
    sender = getattr(event, "user_id", None)
    self_id = getattr(event, "self_id", None)
    if sender is not None and self_id is not None and str(sender) == str(self_id):
        # A self-sent private event identifies the recipient in target_id.
        # Never use the bot's own user_id as the person being authorized.
        sender = getattr(event, "target_id", None) or getattr(event, "peer_id", None)
    text = str(sender) if sender is not None else ""
    if not text.isdecimal() or int(text) <= 0 or (self_id is not None and text == str(self_id)):
        return None
    return text


def _load_private_configs() -> dict[str, Any]:
    if not PRIVATE_CONFIG_PATH.exists():
        return {}
    data = json.loads(PRIVATE_CONFIG_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("users", {}), dict):
        raise ValueError("Invalid private permission file")
    return data.get("users", {})


def get_private_config(user_id: str | int | None) -> GroupConfig:
    if user_id is None:
        return DEFAULT_PRIVATE_CONFIG
    try:
        raw = _load_private_configs().get(str(user_id))
    except (OSError, ValueError):
        logger.warning("Cannot read private permissions; access remains disabled")
        return DEFAULT_PRIVATE_CONFIG
    return _private_config(raw)


def _private_config(raw: Any) -> GroupConfig:
    if not isinstance(raw, dict):
        return DEFAULT_PRIVATE_CONFIG
    if any(key in raw and not isinstance(raw[key], bool) for key in ("algo_enabled", "emoji_enabled", "mines_enabled", "search_enabled")):
        return DEFAULT_PRIVATE_CONFIG
    return _normalize_group_config({**raw, "mines_enabled": False}, default=DEFAULT_PRIVATE_CONFIG)


def contact_configs(*, private: bool) -> dict[str, GroupConfig]:
    """Read each file once for a directory report. Never create missing entries."""
    if private:
        return {uid: _private_config(raw) for uid, raw in _load_private_configs().items()}
    return {gid: _normalize_group_config(raw) for gid, raw in _load_group_configs().items()}


def set_private_config(user_id: str | int, config: GroupConfig) -> None:
    if not str(user_id).isdecimal() or int(user_id) <= 0:
        raise ValueError("Invalid private permission target")
    data = _load_private_configs()
    data[str(user_id)] = asdict(config)
    PRIVATE_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = PRIVATE_CONFIG_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps({"users": data}, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(PRIVATE_CONFIG_PATH)


def config_for_event(event: Event) -> GroupConfig:
    group_id = group_id_from_event(event)
    if group_id is not None:
        return get_group_config(group_id)
    return get_private_config(private_user_from_event(event))


def config_exists_for_event(event: Event) -> bool:
    group_id = group_id_from_event(event)
    if group_id is not None:
        return group_config_exists(group_id)
    user_id = private_user_from_event(event)
    if user_id is None:
        return False
    try:
        return user_id in _load_private_configs()
    except (OSError, ValueError):
        return False


def set_config_for_event(event: Event, config: GroupConfig) -> None:
    group_id = group_id_from_event(event)
    if group_id is not None:
        set_group_config(group_id, config)
        return
    user_id = private_user_from_event(event)
    if user_id is None:
        raise ValueError("Private event is missing its recipient")
    set_private_config(user_id, config)


def bot_enabled_for_event(event: Event) -> bool:
    config = config_for_event(event)
    return config.algo_enabled or config.emoji_enabled or config.mines_enabled or config.search_enabled


def conversation_key(event: Event) -> str:
    group_id = group_id_from_event(event)
    if group_id is not None:
        return f"group:{group_id}"
    user_id = private_user_from_event(event)
    return f"private:{user_id}" if user_id is not None else "global"


def parse_init_config_args(text: str, *, base: GroupConfig | None = None) -> InitConfigArgs | None:
    tokens = text.split()
    if not 1 <= len(tokens) <= 6:
        return None

    parsed: dict[str, str] = {}
    for token in tokens:
        if ":" not in token:
            return None
        key, value = token.split(":", 1)
        if key == 'ask':
            key = 'search'
        if key == "min":
            key = "mines"
        if key in parsed:
            return None
        parsed[key] = value

    if not set(parsed) <= {"algo", "rank", "giveup", "emoji", "mines", "search"}:
        return None

    current = base or DEFAULT_GROUP_CONFIG
    algo = _parse_enabled(parsed.get("algo", _format_enabled(current.algo_enabled)))
    emoji = _parse_enabled(parsed.get("emoji", _format_enabled(current.emoji_enabled)))
    rank = parsed.get("rank", current.rank_mode)
    giveup = parsed.get("giveup", str(current.giveup_count))
    mines = _parse_enabled(parsed.get("mines", _format_enabled(current.mines_enabled)))
    search = _parse_enabled(parsed.get('search',_format_enabled(current.search_enabled)))
    if mines is None or algo is None or emoji is None or search is None or rank not in {"self", "all"}:
        return None
    if not re.fullmatch(r"\d{1,3}", giveup):
        return None
    giveup_count = int(giveup)
    if giveup_count < 1:
        return None

    return InitConfigArgs(
        algo_enabled=algo,
        rank_mode=rank,  # type: ignore[arg-type]
        giveup_count=giveup_count,
        emoji_enabled=emoji,
        mines_enabled=mines,
        search_enabled=search,
    )


def init_args_to_config(args: InitConfigArgs) -> GroupConfig:
    return GroupConfig(
        algo_enabled=args.algo_enabled,
        rank_mode=args.rank_mode,
        giveup_count=args.giveup_count,
        emoji_enabled=args.emoji_enabled,
        mines_enabled=args.mines_enabled,
        search_enabled=args.search_enabled,
    )


def format_group_config(group_id: str | int | None, config: GroupConfig) -> str:
    return (
        f"/initialize algo:{_format_enabled(config.algo_enabled)} "
        f"rank:{config.rank_mode} "
        f"giveup:{config.giveup_count} "
        f"emoji:{_format_enabled(config.emoji_enabled)}"
        + (f" mines:{_format_enabled(config.mines_enabled)}" if group_id is not None else "")
        + f" ask:{_format_enabled(config.search_enabled)}"
    )


def algo_enabled_for_event(event: Event) -> bool:
    return config_for_event(event).algo_enabled


def emoji_enabled_for_event(event: Event) -> bool:
    return config_for_event(event).emoji_enabled


def mines_enabled_for_event(event: Event) -> bool:
    return group_id_from_event(event) is not None and config_for_event(event).mines_enabled


def search_enabled_for_event(event: Event) -> bool:
    return config_for_event(event).search_enabled


def rank_mode_for_event(event: Event) -> RankMode:
    return config_for_event(event).rank_mode


def giveup_count_for_event(event: Event) -> int:
    return config_for_event(event).giveup_count


def _parse_enabled(value: str) -> bool | None:
    if value == "enable":
        return True
    if value == "disable":
        return False
    return None


def _format_enabled(value: bool) -> str:
    return "enable" if value else "disable"


def _normalize_group_config(raw: Any, *, default: GroupConfig = DEFAULT_GROUP_CONFIG) -> GroupConfig:
    if not isinstance(raw, dict):
        return default
    rank_mode = raw.get("rank_mode")
    giveup_count = raw.get("giveup_count")
    if rank_mode not in {"self", "all"}:
        rank_mode = default.rank_mode
    if not isinstance(giveup_count, int) or giveup_count < 1:
        giveup_count = default.giveup_count
    return GroupConfig(
        algo_enabled=bool(raw.get("algo_enabled", default.algo_enabled)),
        rank_mode=rank_mode,
        giveup_count=giveup_count,
        emoji_enabled=bool(raw.get("emoji_enabled", default.emoji_enabled)),
        mines_enabled=raw.get("mines_enabled", default.mines_enabled) is True,
        search_enabled=raw.get('search_enabled', default.search_enabled) is True,
    )


def _load_group_configs() -> dict[str, Any]:
    if not GROUP_CONFIG_PATH.exists():
        return {}
    try:
        data = json.loads(GROUP_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Failed to load group config")
        return {}
    if not isinstance(data, dict):
        return {}
    groups = data.get("groups", {})
    return groups if isinstance(groups, dict) else {}


def _save_group_configs(groups: dict[str, Any]) -> None:
    GROUP_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    GROUP_CONFIG_PATH.write_text(
        json.dumps({"groups": groups}, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
