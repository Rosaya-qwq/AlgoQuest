from __future__ import annotations

from bot.services.group_config import GroupConfig
from bot.services.branding import app_name


ADMIN_HELP_TEXT = """/set rating <uid> <整数> - 超管设置用户AQ Rating\n/set rating all [整数] - 超管统一重置所有已知用户Rating\n/contest help - 私聊建赛、修改题单和删除比赛\n/contest list all - 超管看包括结束场次的全部比赛\n/giveup <cf|at> <难度> - 直接放弃这题，发题解，再换一道
/rank - 看AQ排行榜，群管理也能用
/pass <cf|at> <难度> - 管理员引用用户提交，直接判过并记录解题数
/add <uid> - 拉黑这个用户
/remove <uid> - 解除拉黑
/del <uid> - 超管清除这个用户的练习解题记录
/init <algo:enable|disable> <rank:self|all> <giveup:count> <emoji:enable|disable> - 超管或 Bot 自己改这里的配置，只填要改的项就行
/init algo:enable - 开启这里的算法功能，其他配置不动
/config - 看这里的配置
/star [+-] [题号] - 看自己的收藏，也可以引用题解收藏或取消收藏
/emoji <表情或ID> - 给消息贴 QQ 表情，有引用就贴引用的那条；单发一个表情也会跟贴
/emoji <名称> - 引用一张图或表情包，改预览名字再发出来
/emoji <表情>=<ID> / <表情>!=<ID> - 超管绑定或删除表情对应的 QQ 回应 ID"""


def admin_help_text() -> str:
    return ADMIN_HELP_TEXT


def group_help_text(config: GroupConfig, *, private: bool = False) -> str:
    lines = [app_name(), "/ping - 看看我在不在", "/help - 看现在能用的命令"]
    if config.algo_enabled:
        if private:
            giveup_help = "/giveup <cf|at> <难度> - 放弃这题，换下一题" if config.giveup_count == 1 else f"/giveup <cf|at> <难度> - 投票放弃这题，凑齐 {config.giveup_count} 人就换题"
        else:
            giveup_help = f"/giveup <cf|at> <难度> - 投票放弃这题，凑齐 {config.giveup_count} 人就换题"
        lines.extend(
            [
                "/contest list - 看接下来按时间排序的比赛",
                "/cur A / /submit A 思路 - 当前比赛私聊看题、交题；字母区分大小写",
                "/rank <比赛ID> / /ranklist <比赛ID> - 看比赛ACM榜",
                "/rating - 看自己的AQ Rating及CF/AT题目刻度对照",
                "/cur <cf|at> <难度> - 再看一下这题",
                "/submit <cf|at> <难度> <思路> - 交思路；补充时可以引用自己的同题提交，支持链式引用",
                "/star [+-] [题号] - 看收藏、收藏或取消收藏 CF/AT 题目，也可以引用题解",
                giveup_help,
                "/rank - 看自己的AQ Rating和解题记录" if config.rank_mode == "self" else "/rank - 看AQ排行榜，同分比五档过题数",
            ]
        )
    if config.emoji_enabled:
        lines.append("/emoji <表情或ID> - 给消息贴 QQ 表情")
        lines.append("/emoji <名称> - 引用一张图或表情包，改预览名字再发出来")
    return "\n".join(lines)
