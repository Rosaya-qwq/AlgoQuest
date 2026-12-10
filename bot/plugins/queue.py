from nonebot import on_command
from nonebot.adapters.onebot.v11 import Bot,PrivateMessageEvent
from bot.services.commands import command_aliases
from bot.services.permissions import is_superuser
from bot.services.judge_queue import snapshot
from bot.services.user_names import resolve_user_name

queue_cmd=on_command('queue',aliases=command_aliases('queue'),priority=4,block=True)


@queue_cmd.handle()
async def handle_queue(bot: Bot,event: PrivateMessageEvent):
    if not is_superuser(event):
        await queue_cmd.finish()
    entries=snapshot(str(bot.self_id))
    if not entries:
        await queue_cmd.finish('现在没有正在判或排队的提交。')
    names={}
    for uid in dict.fromkeys(entry.user_id for entry in entries):
        names[uid]=await resolve_user_name(bot,uid)
    lines=[f'当前队列：{len(entries)} 条']
    lines.extend(f'{i}. {names[entry.user_id]}（{entry.user_id}） · {entry.target} · {entry.state}' for i,entry in enumerate(entries,1))
    # Keep messages readable without truncating the queue.
    for start in range(0,len(lines),20):
        await queue_cmd.send('\n'.join(lines[start:start+20]))
    await queue_cmd.finish()
