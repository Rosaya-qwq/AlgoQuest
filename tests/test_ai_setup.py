import asyncio
import base64
import hashlib
import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,AsyncMock
import tarfile

import pytest
from scripts import ai_setup as setup
from bot.services import ai_router


def test_login_logout_status_use_only_bot_home_and_subscription_auth(monkeypatch,tmp_path):
    monkeypatch.setenv('GPT_CODEX_HOME',str(tmp_path/'bot-login'))
    monkeypatch.setenv('GPT_CODEX_COMMAND','fixture-codex')
    monkeypatch.setenv('OPENAI_API_KEY','test-only-no-api-billing')
    monkeypatch.setenv('CODEX_API_KEY','test-only-no-api-billing')
    call=Mock(return_value=0)
    monkeypatch.setattr(setup.subprocess,'call',call)
    for action,prefix in [('login',['fixture-codex','login','--device-auth']),('logout',['fixture-codex','logout']),('status',['fixture-codex','login','status'])]:
        assert setup.main([action])==0
        argv=call.call_args.args[0]
        env=call.call_args.kwargs['env']
        assert argv[:len(prefix)]==prefix
        assert 'forced_login_method="chatgpt"' in argv
        assert env['CODEX_HOME']==str(tmp_path/'bot-login')
        assert 'OPENAI_API_KEY' not in env and 'CODEX_API_KEY' not in env
    assert setup.main(['login','--browser'])==0
    assert '--device-auth' not in call.call_args.args[0]


def test_switch_account_logs_out_then_logs_in_and_stops_if_logout_fails(monkeypatch):
    auth=Mock(return_value=0)
    monkeypatch.setattr(setup,'auth_command',auth)
    assert setup.main(['switch-account','--browser'])==0
    assert [call.args[0] for call in auth.call_args_list]==['logout','login']
    assert auth.call_args.kwargs['browser'] is True
    auth.reset_mock();auth.return_value=1
    assert setup.main(['switch-account'])==1
    auth.assert_called_once_with('logout')


@pytest.mark.parametrize('action',['login','switch-account','install-codex','quota','test','logout','status'])
def test_setup_automatically_starts_proxy_only_for_online_actions(monkeypatch,action):
    events=[]
    start=Mock(side_effect=lambda:events.append('proxy') or 'reused')
    monkeypatch.setattr(setup,'ensure_proxy',start)
    monkeypatch.setattr(setup,'auth_command',lambda *args,**kwargs:events.append('auth') or 0)
    monkeypatch.setattr(setup,'install_codex',lambda *args:events.append('install'))
    async def quota():events.append('quota')
    async def trial(*args,**kwargs):events.append('test');return 0
    monkeypatch.setattr(setup,'quota_status',quota)
    monkeypatch.setattr(setup,'trial',trial)
    assert setup.main([action])==0
    if action in {'logout','status'}:start.assert_not_called()
    else:
        start.assert_called_once()
        assert events[0]=='proxy'


@pytest.mark.parametrize('profile',['practice','contest'])
@pytest.mark.parametrize('allowed',[False,True])
def test_trial_checks_reserve_and_only_performs_one_short_request(monkeypatch,allowed,profile):
    complete=AsyncMock(return_value='OK')
    class FakeRPC:
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def quota(self):return ai_router.Quota(50 if allowed else 9,allowed,'ready' if allowed else 'reserve')
        async def complete(self,**kwargs):return await complete(**kwargs)
    monkeypatch.setattr(setup,'CodexRPC',FakeRPC)
    monkeypatch.setenv('GPT_MODEL','gpt-6.1-sol')
    monkeypatch.setenv('GPT_CONTEST_MODEL','gpt-6.1-terra')
    monkeypatch.setenv('GPT_JUDGE_REASONING_EFFORT','high')
    monkeypatch.setenv('GPT_CONTEST_REASONING_EFFORT','medium')
    assert asyncio.run(setup.trial(profile))==(0 if allowed else 2)
    if allowed:
        complete.assert_awaited_once()
        assert complete.call_args.kwargs['prompt']=='只回复OK。'
        assert complete.call_args.kwargs['effort']==('medium' if profile=='contest' else 'high')
        assert complete.call_args.kwargs['model']==('gpt-6.1-terra' if profile=='contest' else 'gpt-6.1-sol')
    else:complete.assert_not_awaited()


@pytest.mark.parametrize('valid_checksum',[False,True])
def test_official_codex_install_verifies_package_integrity(monkeypatch,tmp_path,valid_checksum):
    raw=io.BytesIO()
    with tarfile.open(fileobj=raw,mode='w:gz') as archive:
        body=b'fixture binary'
        member=tarfile.TarInfo('package/vendor/platform/bin/codex');member.size=len(body)
        archive.addfile(member,io.BytesIO(body))
    content=raw.getvalue()
    digest=base64.b64encode(hashlib.sha512(content if valid_checksum else b'other').digest()).decode()
    metadata={'dist':{'tarball':'https://example.invalid/codex.tgz','integrity':'sha512-'+digest}}
    def get(url):
        if url.endswith('/latest'):return SimpleNamespace(json=lambda:{'version':'0.174.0'})
        if url.endswith('.tgz'):return SimpleNamespace(content=content)
        return SimpleNamespace(json=lambda:metadata)
    monkeypatch.setattr(setup,'_get',get)
    monkeypatch.setattr(setup.platform,'system',lambda:'Linux')
    monkeypatch.setattr(setup.platform,'machine',lambda:'x86_64')
    monkeypatch.setattr(setup,'PRIVATE_DIR',tmp_path)
    if not valid_checksum:
        with pytest.raises(RuntimeError,match='checksum'):setup.install_codex('latest')
        assert not (tmp_path/'bin/codex').exists()
    else:
        setup.install_codex('latest')
        assert (tmp_path/'bin/codex').read_bytes()==b'fixture binary'
