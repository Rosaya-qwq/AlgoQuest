from bot.services.group_config import GroupConfig
from bot.services.help_text import admin_help_text, group_help_text


def test_user_help_does_not_include_admin_commands() -> None:
    text = group_help_text(GroupConfig())
    assert "/current <codeforces|atcoder> <难度>" not in text
    assert "/giveup <codeforces|atcoder> <难度>" not in text
    assert "/random <难度>" not in text
    assert "/add <uid>" not in text
    assert "/remove <uid>" not in text
    assert "/emoji <表情" not in text
    assert "/emojilist" not in text
    assert "/search [关键词] [图片]" not in text
    assert "/star" not in text


def test_admin_help_lists_admin_commands() -> None:
    text = admin_help_text()
    assert "/giveup <codeforces|atcoder> <难度>" in text
    assert "/pass <codeforces|atcoder> <难度>" in text
    assert "/add <uid>" in text
    assert "/remove <uid>" in text
    assert "/queue" in text
    assert "/initialize algo:enable" in text
    assert 'search:enable' in text
    assert "/emojilist" not in text


def test_group_help_respects_feature_flags() -> None:
    disabled = group_help_text(GroupConfig())
    algo = group_help_text(GroupConfig(algo_enabled=True, rank_mode="all", giveup_count=3, emoji_enabled=False))
    emoji = group_help_text(GroupConfig(algo_enabled=False, emoji_enabled=True))

    assert "/current <codeforces|atcoder> <难度>" not in disabled
    assert "/emoji <表情或ID>" not in disabled
    assert "/giveup <codeforces|atcoder> <难度>" in algo
    assert "/star [+-] [题号]" in algo
    assert "凑齐 3 人" in algo
    assert "/ranklist - 看完整排行榜" in algo
    assert "/emoji <表情或ID>" in emoji
    assert "/emoji <名称>" in emoji


def test_search_help_is_shown_only_when_enabled():
    assert '/search' not in group_help_text(GroupConfig())
    text=group_help_text(GroupConfig(search_enabled=True))
    assert '/search' in text and '合并转发' in text
