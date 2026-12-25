from __future__ import annotations
from bot.services.group_config import GroupConfig
from bot.services.branding import app_name
from bot.services.commands import abbreviation_help


def admin_help_text(*,superuser: bool=True) -> str:
    lines=[
        '/giveup <codeforces|atcoder> <难度> - 群内直接放弃并换题',
        '/pass <codeforces|atcoder> <难度> - 群内引用用户提交，直接判过',
        '/ranklist - 群内查看完整排行榜',
    ]
    if superuser:
        lines.extend([
            '/queue（/que） - 私聊查看正在判与排队的提交',
            '/set rating <uid> <整数> - 修改某个人的 AQ Rating',
            '/set rating all [整数] - 修改所有人和以后新用户的默认分',
            '/contest help - 私聊创建、修改和删除比赛',
            '/contest list all - 查看包括已结束场次的全部比赛',
            '/add <uid> / /remove <uid> - 拉黑或解除拉黑',
            '/delete <uid> - 清除用户的练习解题记录',
            '/initialize algo:enable rank:self giveup:2 emoji:disable - 修改当前会话配置，可只填部分项',
            '/initialize mines:enable 或 /init min:enable - 在群内开启扫雷，默认关闭',
            '/initialize search:enable - 在当前群或私聊开启搜索',
            '/configuration（/config、/conf） - 群内查看本群配置，超管私聊列出全部群和好友配置',
            '/mines（/min） - 超管私聊查看各群题号，/mines rank 查看扫雷总榜',
            '/emoji <表情>=<ID> / <表情>!=<ID> - 绑定或删除 QQ 回应 ID',
        ])
    return '\n'.join(lines)


def group_help_text(config: GroupConfig, *, private: bool=False) -> str:
    lines=[app_name(),'/ping - 看看我在不在','/help - 查看当前权限下的命令']
    if config.algo_enabled or private:
        lines.extend([
            '/contest list - 看接下来的比赛',
            '/current A - 比赛中私聊看题，字母区分大小写',
            '/submit A 完整思路 - 比赛中私聊交题，不支持引用补充',
            '/ranklist <比赛ID> - 看比赛榜',
            '/rating - 看自己的 AQ Rating 和题目刻度对照',
        ])
    if config.algo_enabled:
        lines.extend([
            '/current <codeforces|atcoder> <难度> - 再看一下当前练习题',
            '/submit <codeforces|atcoder> <难度> <思路> - 提交练习思路，可引用自己的同题提交补充',
            '/giveup <codeforces|atcoder> <难度> - '+('放弃并换题' if private and config.giveup_count==1 else f'投票放弃，凑齐 {config.giveup_count} 人换题'),
            '/star [+-] [题号] - 查询、收藏或取消收藏，也可以引用题解',
            '/ranklist - '+('看自己的分数和过题记录' if config.rank_mode=='self' else '看完整排行榜'),
        ])
    if config.mines_enabled and not private:
        lines.extend(['/mines（/min） - 查看群棋盘，空闲时随机开局，可指定 QM、5x5',
                      '/mines mode（/min mod） - 查看扫雷模式一览图',
                      '/min 8H 7D - 多选查看线索范围和关联线索，不和报格混用',
                      '/mines 2B. C4* - 可混报安全格（.）和雷（*），/mines help 查看玩法',
                      "/mines example E'（/min exa E'） - 查看单条规则的正反例",
                      '/mines rank（/min ran） - 查看本群完成榜，超管看跨群总榜'])
    if config.emoji_enabled:
        lines.extend(['/emoji <表情或ID> - 给消息贴 QQ 表情','/emoji <名称> - 引用一张图片，改预览名字后重发'])
    if config.search_enabled:
        lines.append('/search（/sea） 关键词 [图片] - 联网搜索，先发结果图，再合并转发最多5张相关图片；也可引用图片')
    lines.extend(['',abbreviation_help()])
    return '\n'.join(lines)
