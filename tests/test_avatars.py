import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
from PIL import Image

from bot.services import avatars, contest_render

REAL_DOWNLOAD = avatars.download_avatars


def png():
    output=io.BytesIO()
    Image.new('RGB',(90,60),'#aabbcc').save(output,format='PNG')
    return output.getvalue()


def test_download_deduplicates_valid_uids_and_ignores_corrupt_or_large_images(monkeypatch):
    calls=[]
    def handle(request):
        uid=request.url.params['nk'];calls.append(uid)
        data=png() if uid=='10001' else b'invalid' if uid=='10002' else b'x'*(avatars.MAX_AVATAR_BYTES+1)
        return httpx.Response(200,content=data)
    real=httpx.AsyncClient
    monkeypatch.setattr(avatars.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    result=asyncio.run(REAL_DOWNLOAD(['10001','10001','10002','10003','invalid','1'],size=52))
    assert sorted(calls)==['10001','10002','10003']
    assert list(result)==['10001'] and result['10001'].size==(52,52)


def test_batch_deadline_cancels_stalled_downloads_without_blocking_the_board(monkeypatch):
    entered,cancelled=[],[]
    async def handle(request):
        uid=request.url.params['nk'];entered.append(uid)
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(uid)
    real=httpx.AsyncClient
    monkeypatch.setattr(avatars.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    monkeypatch.setattr(avatars,'AVATAR_BATCH_SECONDS',0.02)
    assert asyncio.run(REAL_DOWNLOAD([str(10000+i) for i in range(20)]))=={}
    assert 0<len(entered)<=6 and sorted(entered)==sorted(cancelled)


def test_avatar_uris_are_self_contained_and_use_no_disk(monkeypatch,tmp_path):
    monkeypatch.setattr(avatars,'download_avatars',AsyncMock(return_value={'10001':Image.new('RGBA',(52,52),'blue')}))
    result=asyncio.run(avatars.avatar_data_uris(['10001']))
    assert result['10001'].startswith('data:image/png;base64,')
    assert not list(tmp_path.iterdir())
    cell=contest_render._player_cell('10001','<Rosaya>',result)
    assert '<img class="avatar"' in cell and '&lt;Rosaya&gt;' in cell
    assert '<img' not in contest_render._player_cell('10001','A',{'10001':'https://external.invalid/a.png'})


def test_rating_card_fetches_only_selected_player_and_shows_both_components(monkeypatch,tmp_path):
    download=AsyncMock(return_value={'10001':'data:image/png;base64,AAAA'})
    render=AsyncMock(side_effect=lambda cid,title,document:contest_render.ImageNotice(tmp_path/'card.png',title,document))
    monkeypatch.setattr(contest_render,'avatar_data_uris',download)
    monkeypatch.setattr(contest_render,'render_notice',render)
    record={'id':1,'spec':SimpleNamespace(name='测试杯')}
    result={uid:{'solved':2,'penalty_seconds':100,'old_rating':500,'performance':2441,'new_rating':1206,'delta':706,
                 'performance_delta':706,'rank_bonus':0} for uid in ['10001','10002']}
    notice=asyncio.run(contest_render.render_ratings(record,result,{'10001':'蓝毛'},user_id='10001'))
    download.assert_awaited_once_with(['10001'])
    assert '10002' not in notice.document
    assert '表现调整' in notice.document and '名次加成' in notice.document
    assert '+706' in notice.document and 'data:image/png;base64,AAAA' in notice.document


def test_legacy_settlement_retains_historical_total_without_inventing_components():
    record={'id':1,'spec':SimpleNamespace(name='历史杯')}
    results={'10001':{'solved':1,'penalty_seconds':0,'old_rating':500,'performance':3122,'delta':105,'new_rating':605}}
    _,document=contest_render.ratings_document(record,results,{'10001':'Rosaya'})
    assert '+105' in document and '>605<' in document
    assert document.count('>—</td>')==2
