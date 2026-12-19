import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nonebot.adapters.onebot.v11 import Message
from nonebot.exception import FinishedException

from bot.services import contest_store as store,contest_play as play,contest_board as board,submission
from bot.services import contest_render as rendering,user_names
from bot.services.contest_config import ContestSpec


@pytest.fixture
def games(monkeypatch,tmp_path):
    clock=[1000]
    monkeypatch.setattr(store,'CONTEST_DB_PATH',tmp_path/'contests.sqlite3')
    monkeypatch.setattr(store.time,'time',lambda:clock[0])
    spec=ContestSpec('first',1200)
    item={'uid':'cf:1A','source':'cf','canonical':'CF1A','key':'1A','url':'https://example.test/1A','rating':1500,'difficulty':'medium','ref':{}}
    record=store.create_contest(spec,bot_id='10000',creator_id='90001')
    record=store.save_prepared(record['id'],[item],'test')
    return clock,spec,record,item


def test_deleted_public_id_is_reused_with_independent_history_and_duplicate_delete_guard(games):
    clock,spec,old,item=games
    target=store.deletion_target('C000001',bot_id='10000',user_id='90001',message_id='11')
    store.delete_contest(target,bot_id='10000')
    new=store.create_contest(replace(spec,name='second'),bot_id='10000',creator_id='90001')
    assert new['id']!=old['id'] and new['public_id']==old['public_id']==1
    assert store.contest_id(new)=='C000001'
    assert store.resolve_id('C000001',bot_id='10000')==new['id']
    assert store.resolve_id('R'+str(old['id']),bot_id='10000',include_deleted=True)==old['id']
    repeated=store.deletion_target('C000001',bot_id='10000',user_id='90001',message_id='11')
    assert repeated==old['id']
    store.delete_contest(repeated,bot_id='10000')
    assert store.get_contest(new['id'])['status']=='preparing'
    assert store.deletion_target('C000001',bot_id='10000',user_id='90001',message_id='12')==new['id']


def test_ended_contest_is_listed_by_all_and_can_be_deleted_without_rating_rollback(games):
    clock,spec,record,item=games
    clock[0]=spec.start_at
    store.start_due_contests()
    row,_,_=play.begin_submission(record['id'],1,bot_id='10000',user_id='10001',message_id=1,solution='outline',received_at=spec.start_at+1)
    play.finish_submission(row['id'],'ACCEPTED')
    clock[0]=spec.end_at
    store.start_due_contests()
    board.next_roll_event(record['id'])
    board.mark_published(record['id'])
    play.settle_contest(record['id'])
    before=play.account_rating('10000','10001')
    assert '已结束' in store.upcoming_text('10000',include_ended=True)
    assert 'first' not in store.upcoming_text('10000')
    store.delete_contest(record['id'],bot_id='10000')
    assert play.account_rating('10000','10001')==before
    assert play.has_settlement(record['id'])
    assert 'first' not in store.upcoming_text('10000',include_ended=True)


def test_last_ac_breaks_equal_solved_and_minute_penalty_but_hidden_ac_never_leaks(games):
    clock,spec,record,item=games
    clock[0]=spec.start_at
    store.start_due_contests()
    for uid,second in [('10001',61),('10002',62)]:
        row,_,_=play.begin_submission(record['id'],1,bot_id='10000',user_id=uid,message_id=1,solution='outline',received_at=spec.start_at+second)
        play.finish_submission(row['id'],'ACCEPTED')
    clock[0]=spec.start_at+120
    rows,_=board.standings(record['id'])
    assert [row['rank'] for row in rows]==[1,2]
    assert [row['penalty'] for row in rows]==[1,1]
    assert board.cell_text(rows[0]['cells'][0])=='+0/1'
    assert 'ACM：' not in board.rank_text(record['id'])


def test_bulk_reset_all_known_users_is_integer_scoped_and_preserves_snapshots(games,monkeypatch):
    clock,spec,record,item=games
    monkeypatch.setattr(submission,'_load_stats',lambda:{'users':{'10001':{},'10003':{},'10000':{}}})
    play.set_account_rating('10000','10001',1900,actor_id='90001')
    play.set_account_rating('10000','10002',2100,actor_id='90001')
    play.set_account_rating('other','10001',2800,actor_id='90001')
    clock[0]=spec.start_at
    store.start_due_contests()
    assert play.reset_account_ratings('10000',1600,actor_id='90001')==3
    assert play.account_ratings('10000')=={'10001':1600,'10002':1600,'10003':1600}
    assert play.account_rating('other','10001')==2800
    with store.connection() as db:
        assert db.execute('SELECT rating FROM contest_rating_snapshots WHERE contest_id=? AND user_id=?',(record['id'],'10001')).fetchone()[0]==1900
        assert db.execute('SELECT count(*) FROM contest_rating_adjustments WHERE after_rating=1600').fetchone()[0]==3
    with pytest.raises(store.ContestError): play.reset_account_ratings('10000',1600.5,actor_id='90001')


def test_reset_persists_default_for_new_users_and_future_contests(games,monkeypatch):
    clock,spec,record,item=games
    monkeypatch.setattr(submission,'_load_stats',lambda:{'users':{}})
    monkeypatch.setenv('AQ_INITIAL_RATING','1500')
    assert play.reset_account_ratings('10000',500,actor_id='90001')==0
    # Read through fresh database connections, as after a process restart.
    monkeypatch.setenv('AQ_INITIAL_RATING','1800')
    assert store.initial_rating('10000')==500
    assert play.account_rating('10000','99999')==500
    assert play.account_rating('other','99999')==1800
    assert store.get_contest(record['id'])['initial_rating']==500
    future=store.create_contest(replace(spec,name='next',start_at=spec.end_at+1800),bot_id='10000',creator_id='90001')
    assert future['initial_rating']==500
    assert play.account_ratings('10000')=={}


def test_username_api_is_preferred_and_group_card_is_never_used():
    async def run():
        bot=SimpleNamespace(self_id='10000',call_api=AsyncMock(return_value={'nickname':'真正用户名','card':'错误群名片'}))
        event=SimpleNamespace(user_id=10001,sender=SimpleNamespace(nickname='旧用户名',card='另一个群名片'))
        assert await user_names.resolve_user_name(bot,'10001',event=event)=='真正用户名'
        assert await user_names.resolve_user_name(bot,'10001')=='真正用户名'
        bot.call_api.assert_awaited_once_with('get_stranger_info',user_id=10001,no_cache=False)
        other=SimpleNamespace(self_id='other',call_api=AsyncMock(side_effect=RuntimeError('offline')))
        assert await user_names.resolve_user_name(other,'10001',event=event)=='旧用户名'
        unknown=SimpleNamespace(user_id=10002,sender=SimpleNamespace(nickname='10002',card='不得展示'))
        assert await user_names.resolve_user_name(other,'10002',event=unknown)=='用户 10002'
    asyncio.run(run())


def test_board_html_has_colored_cells_real_names_and_explicit_plus_zero(games):
    _,_,record,item=games
    record['official_order']=[item['uid']]
    rows=[{'rank':1,'user_id':'10001','name':'10001','solved':1,'penalty':3,'cells':[{'accepted':True,'accepted_at':180,'wrong':0,'elapsed':3,'pending':0}]}]
    document=rendering.standings_document(record,rows,{'10001':'蓝毛<&>'},'测试榜')
    assert '蓝毛&lt;&amp;&gt;' in document and '+0' in document
    assert 'cell first' in document and '<table' in document
    assert 'ACM：' not in document and 'CF1A' not in document and 'check-in' not in document


def test_real_board_and_rating_images_are_rendered_with_shared_pipeline(games,monkeypatch,tmp_path):
    from PIL import Image
    clock,spec,record,item=games
    monkeypatch.setattr(rendering,'BOARD_DIR',tmp_path/'boards')
    clock[0]=spec.start_at
    store.start_due_contests()
    row,_,_=play.begin_submission(record['id'],1,bot_id='10000',user_id='10001',message_id=1,solution='outline',received_at=spec.start_at+61)
    play.finish_submission(row['id'],'ACCEPTED')
    clock[0]=spec.start_at+120
    async def run():
        names={'10001':'蓝毛😡'}
        standings=await rendering.render_standings(record['id'],bot_id='10000',names=names)
        result={'10001':{'solved':1,'penalty_seconds':60,'performance':1800,'old_rating':1500,'new_rating':1596,'delta':96}}
        change=await rendering.render_ratings(record,result,names)
        from io import BytesIO
        for notice in [standings,change]:
            assert notice.path is None and Image.open(BytesIO(notice.png)).width==1180
            assert '蓝毛' in notice.document and 'ACM：' not in notice.document
        assert not list(tmp_path.rglob("*.png"))
        final=await rendering.render_standings(record['id'],bot_id='10000',names=names,final=True)
        assert final.path.is_file() and final.png is None
        assert Image.open(final.path).width==1180
    asyncio.run(run())



def test_manual_reset_during_contest_keeps_snapshot_and_reports_actual_balance(games):
    clock,spec,record,item=games
    play.set_account_rating('10000','10001',1500,actor_id='90001')
    clock[0]=spec.start_at
    store.start_due_contests()
    row,_,_=play.begin_submission(record['id'],1,bot_id='10000',user_id='10001',message_id=1,solution='outline',received_at=spec.start_at+1)
    play.finish_submission(row['id'],'ACCEPTED')
    play.set_account_rating('10000','10001',1700,actor_id='90001')
    clock[0]=spec.end_at
    store.start_due_contests()
    board.next_roll_event(record['id'])
    board.mark_published(record['id'])
    result=play.settle_contest(record['id'])['10001']
    assert result['old_rating']==1500
    assert result['before_rating']==1700
    assert result['performance_delta']==result['delta']==43
    assert result['rank_bonus']==0
    assert result['new_rating']==1743  # Add the snapshot-based delta to the actual balance.
    assert play.account_rating('10000','10001')==1743
    assert play.account_rating('10000','10001')==1743
