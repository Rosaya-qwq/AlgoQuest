"""XCPC-style standings and rating tables using the shared HTML renderer."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import html
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

from bot.services import contest_board as board, contest_store as store
from bot.services.avatars import avatar_data_uris
from bot.services.contest_config import problem_label
from bot.services.html_render import build_html, render_html_to_png
from bot.services.paths import runtime_data_dir
from bot.services.rating_colors import rating_hex

BOARD_DIR=runtime_data_dir()/"contests/boards"


@dataclass(frozen=True)
class ImageNotice:
    path: Path | None
    summary: str
    document: str
    width: int = 1180
    png: bytes | None = None


def _escape(value) -> str:
    return html.escape(str(value))


def table_document(title: str,body: str) -> str:
    page=BeautifulSoup(build_html(title=title,blocks=[]),"html.parser")
    card=page.select_one('.card')
    card.append(BeautifulSoup(body,"html.parser"))
    for footer in card.select('.footer'): footer.decompose()
    css=page.new_tag('style')
    css.string='''
      body{padding:24px;background:#eef2f7;font-size:15px;line-height:1.4}.card{max-width:none;padding:26px 26px 20px;box-shadow:none}
      h1{font-size:25px;margin-bottom:24px}table{width:100%;margin:0;border-collapse:separate;border-spacing:0;border:1px solid #e1e7f0;border-radius:12px;overflow:hidden}
      th{background:#edf3fa;color:#637189;font-size:13px;font-weight:600;height:46px;white-space:nowrap}td,th{border:0;border-bottom:1px solid #e4e9f1;padding:12px 9px;text-align:center}
      td{height:65px}tr:last-child td{border-bottom:0}tr:nth-child(even){background:#f8fafc}.name{text-align:left;min-width:240px;max-width:320px;overflow-wrap:anywhere}
      .name b{font-size:16px}.name small{display:block;color:#9aa7ba;margin-top:3px;font-size:11px}.position{font-size:20px;font-weight:800;color:#000000;width:55px}
      .player{display:flex;align-items:center;justify-content:flex-start;gap:12px}.player-text{min-width:0}.player .avatar{display:block;width:52px;height:52px;margin:0;border-radius:50%;object-fit:cover;flex-shrink:0;background:#e8eef6}
      .avatar-fallback{display:flex;align-items:center;justify-content:center;color:#71839e;font-size:19px;font-weight:700;border:1px solid #dfe7f1}
      .position.gold{color:#f59e0b}.position.silver{color:#94a3b8}.position.bronze{color:#b45309}.solved{font-size:21px;font-weight:800;color:#253b59}.penalty{color:#6b7b92;white-space:nowrap}.cell{min-width:58px;font-weight:700;font-size:17px;border-left:1px solid #e7edf5}
      .cell small{display:block;font-size:11px;font-weight:400;margin-top:4px}.ac{background:#d9f4e3;color:#237644}.first{background:#22abb4;color:white}.wa{background:#ffe5e8;color:#bc4c5a}.pending{background:#fff1c7;color:#9a721b}.empty{color:#c6cfdb}
      .positive{color:#139b65;font-weight:700}.negative{color:#d45367;font-weight:700}.rating{font-size:19px;font-weight:800}.muted{color:#94a3b8;font-size:13px}
    '''
    page.head.append(css)
    return str(page)


async def render_notice(cid: int,summary: str,document: str,*,width: int=1180,keep: bool=False) -> ImageNotice:
    # Each live request owns its bytes. The entire group broadcast shares a
    # single payload without racing individual requests for the same table.
    if not keep:
        with tempfile.TemporaryDirectory(prefix="aq-standings-") as folder:
            path=Path(folder)/"reply.png"
            await render_html_to_png(document,path,width=width,fit_content=True)
            return ImageNotice(None,summary,document,width,path.read_bytes())
    digest=hashlib.sha256(('compact-v1'+document).encode()).hexdigest()[:24]
    path=BOARD_DIR/str(cid)/(digest+'.png')
    if not path.is_file():
        await render_html_to_png(document,path,width=width,fit_content=True)
    return ImageNotice(path,summary,document,width)


def _player_cell(uid: str, name: str, avatars: dict[str, str]) -> str:
    uri = avatars.get(str(uid), '')
    # Inline only, so Chromium never waits on or fetches a QQ endpoint.
    avatar = f'<img class="avatar" src="{_escape(uri)}" alt="">' if uri.startswith('data:image/png;base64,') else '<span class="avatar avatar-fallback" aria-hidden="true">U</span>'
    return f'<td class="name tex2jax_ignore"><div class="player">{avatar}<div class="player-text"><b>{_escape(name)}</b><small>{_escape(uid)}</small></div></div></td>'


def standings_document(record,rows,names,title,*,avatars: dict[str,str]|None=None) -> str:
    items=store.ordered_items(record,official=True)
    first={i:min((row['cells'][i]['accepted_at'] for row in rows if row['cells'][i]['accepted']),default=None) for i in range(len(items))}
    headings='<tr><th>#</th><th class="name">选手</th><th>AC</th><th>Penalty</th>'+''.join(f'<th>{problem_label(i+1)}</th>' for i in range(len(items)))+'</tr>'
    body=[]
    for row in rows:
        uid=row['user_id']
        name=names.get(uid) or row['name']
        cells=[]
        for i,cell in enumerate(row['cells']):
            if cell['accepted']:
                color='first' if cell['accepted_at']==first[i] else 'ac'
                content=f'+{cell["wrong"]}<small>{cell["elapsed"]} min</small>'
            elif cell['pending']:
                color='pending'; content=f'?{cell["pending"]}'
            elif cell['wrong']:
                color='wa'; content=f'-{cell["wrong"]}'
            else:
                color='empty'; content='·'
            cells.append(f'<td class="cell {color}">{content}</td>')
        position='position'+{1:' gold',2:' silver',3:' bronze'}.get(row['rank'],'')
        body.append(f'<tr><td class="{position}">{row["rank"]}</td>'+_player_cell(uid,name,avatars or {})+f'<td class="solved">{row["solved"]}</td><td class="penalty">{row["penalty"]} min</td>'+''.join(cells)+'</tr>')
    if not body:
        body=[f'<tr><td colspan="{4+len(items)}" class="muted">还没有提交记录</td></tr>']
    return table_document(title,'<table><thead>'+headings+'</thead><tbody>'+''.join(body)+'</tbody></table>')


async def render_standings(cid: int,*,bot_id: str,names: dict[str,str],final: bool=False,reveal_frozen: bool=False) -> ImageNotice:
    record=store.get_contest(cid,bot_id=bot_id)
    rows,frozen=board.standings(cid,bot_id=bot_id,final=final or reveal_frozen)
    finished=final or board.roll_complete(cid)
    title=f'{record["spec"].name} · {store.contest_id(record)} · '+('最终榜' if finished else '封榜中' if frozen else '实时榜')
    avatars=await avatar_data_uris([row['user_id'] for row in rows])
    document=standings_document(record,rows,names,title,avatars=avatars)
    return await render_notice(cid,title,document,width=max(1180,450+len(record['items'])*68),keep=finished)


def ratings_document(record,results,names,*,user_id: str|None=None,avatars: dict[str,str]|None=None) -> tuple[str,str]:
    rows=[]
    for uid,result in sorted(results.items(),key=lambda entry:(-entry[1]['solved'],entry[1]['penalty_seconds'],entry[1].get('last_accepted_seconds',0),entry[0])):
        if user_id is not None and uid!=str(user_id): continue
        delta=int(result['delta'])
        color='positive' if delta>0 else 'negative' if delta<0 else 'muted'
        before=int(result.get('before_rating',result['old_rating']))
        after=int(result['new_rating'])
        # Older settled records keep their historical totals and have no split.
        components=[]
        for key in ('performance_delta','rank_bonus'):
            value=result.get(key)
            css='positive' if value is not None and value>0 else 'negative' if value is not None and value<0 else 'muted'
            components.append(f'<td class="{css}">{int(value):+d}</td>' if value is not None else '<td class="muted">—</td>')
        rows.append('<tr>'+_player_cell(uid,names.get(uid,uid),avatars or {})+f'<td>{int(result["performance"])}</td><td>{before}</td>'+''.join(components)+f'<td class="{color}">{delta:+d}</td><td class="rating" style="color:{rating_hex(after)}">{after}</td></tr>')
    if not rows: rows=['<tr><td colspan="7" class="muted">本场没有有效参赛者</td></tr>']
    title=f'{record["spec"].name} · AQ Rating结算'
    body='<table><thead><tr><th class="name">选手</th><th>Perf</th><th>Before</th><th>表现调整</th><th>名次加成</th><th>合计</th><th>Rating</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table>'
    return title,table_document(title,body)


async def render_ratings(record,results,names,*,user_id: str|None=None) -> ImageNotice:
    ids=[uid for uid in results if user_id is None or uid==str(user_id)]
    avatars=await avatar_data_uris(ids)
    title,document=ratings_document(record,results,names,user_id=user_id,avatars=avatars)
    return await render_notice(record['id'],title,document)
