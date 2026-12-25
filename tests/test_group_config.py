from pathlib import Path

from bot.services import group_config
from bot.services.group_config import (
    GroupConfig,
    format_group_config,
    get_group_config,
    group_bot_enabled,
    group_config_exists,
    init_args_to_config,
    parse_init_config_args,
    set_group_config,
)


def test_group_config_defaults_to_disabled(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(group_config, "GROUP_CONFIG_PATH", tmp_path / "groups.json")

    config = get_group_config("100")

    assert config == GroupConfig()
    assert not group_config_exists("100")
    assert not group_bot_enabled("100")


def test_parse_init_config_args() -> None:
    parsed = parse_init_config_args("algo:enable rank:all giveup:3 emoji:disable")

    assert parsed is not None
    assert init_args_to_config(parsed) == GroupConfig(
        algo_enabled=True,
        rank_mode="all",
        giveup_count=3,
        emoji_enabled=False,
    )
    assert parse_init_config_args("algo:on rank:all giveup:3 emoji:disable") is None
    assert parse_init_config_args("algo:enable rank:all giveup:0 emoji:disable") is None
    assert parse_init_config_args("algo:enable rank:bad giveup:1 emoji:disable") is None
    assert parse_init_config_args("algo:enable rank:all giveup:1 emoji:disable search:bad") is None


def test_set_and_get_group_config(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(group_config, "GROUP_CONFIG_PATH", tmp_path / "groups.json")
    config = GroupConfig(algo_enabled=True, rank_mode="self", giveup_count=2, emoji_enabled=True)

    set_group_config("100", config)

    assert group_config_exists("100")
    assert group_bot_enabled("100")
    assert get_group_config("100") == config


def test_format_group_config() -> None:
    config = GroupConfig(algo_enabled=True, rank_mode="all", giveup_count=4, emoji_enabled=True)
    text = format_group_config("100", config)

    assert text == "/initialize algo:enable rank:all giveup:4 emoji:enable mines:disable ask:disable"
    assert init_args_to_config(parse_init_config_args(text.removeprefix("/initialize "))) == config


def test_restored_search_permission_is_read_and_other_fields_stay_independent(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(group_config, "GROUP_CONFIG_PATH", tmp_path / "groups.json")
    (tmp_path / "groups.json").write_text(
        '{"groups": {"100": {"algo_enabled": false, "emoji_enabled": false, "search_enabled": true}}}',
        encoding="utf-8",
    )
    assert get_group_config("100") == GroupConfig(search_enabled=True)
    assert group_bot_enabled("100")
    set_group_config("100", GroupConfig(algo_enabled=True))
    assert group_bot_enabled("100")
    assert 'ask:disable' in format_group_config("100", get_group_config("100"))


def test_search_can_be_enabled_without_changing_mines_or_other_permissions():
    base=GroupConfig(mines_enabled=True,giveup_count=4)
    parsed=parse_init_config_args('search:enable',base=base)
    assert init_args_to_config(parsed)==GroupConfig(mines_enabled=True,giveup_count=4,search_enabled=True)
    assert parse_init_config_args('search:enable search:disable') is None
    assert init_args_to_config(parse_init_config_args('ask:enable',base=base))==GroupConfig(mines_enabled=True,giveup_count=4,search_enabled=True)
    assert parse_init_config_args('ask:enable search:disable') is None
