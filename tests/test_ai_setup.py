import asyncio
import base64
import hashlib
import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,AsyncMock
import tarfile

import httpx
import pytest
from scripts import ai_setup as setup
from bot.services import ai_router, codex_update as updates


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


@pytest.mark.parametrize('failure',['checksum','version','url','replace','missing_host','broken_host',None])
def test_official_codex_install_verifies_package_before_replacing(monkeypatch,tmp_path,failure):
    monkeypatch.setattr(updates,'PRIVATE_DIR',tmp_path)
    target=updates._target()
    target.parent.mkdir()
    target.write_bytes(b'old version')
    host=updates._host(target)
    host.write_bytes(b'old host')
    raw=io.BytesIO()
    with tarfile.open(fileobj=raw,mode='w:gz') as archive:
        body=b'fixture binary'
        member=tarfile.TarInfo('package/vendor/platform/bin/'+target.name);member.size=len(body)
        archive.addfile(member,io.BytesIO(body))
        if failure!='missing_host':
            member=tarfile.TarInfo('package/vendor/platform/bin/'+host.name);member.size=len(b'new host')
            archive.addfile(member,io.BytesIO(b'new host'))
    content=raw.getvalue()
    digest=base64.b64encode(hashlib.sha512(b'other' if failure=='checksum' else content).digest()).decode()
    tarball=updates.REGISTRY+'/-/codex-0.180.0-linux-x64.tgz'
    def handle(request):
        url=str(request.url)
        if url.endswith('/latest'):return httpx.Response(200,json={'version':'0.180.0'})
        if url==tarball:return httpx.Response(200,content=content)
        assert url.endswith('/0.180.0-linux-x64')
        return httpx.Response(200,json={'dist':{'tarball':'https://example.org/fake' if failure=='url' else tarball,
                                                'integrity':'sha512-'+digest}})
    monkeypatch.setattr(updates,'_client',lambda:httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(updates.platform,'system',lambda:'Linux')
    monkeypatch.setattr(updates.platform,'machine',lambda:'x86_64')
    def staged_version(path):
        assert path!=target and path.read_bytes()==body
        assert target.read_bytes()==b'old version'
        return '0.179.0' if failure=='version' else '0.180.0'
    monkeypatch.setattr(updates,'_installed',staged_version)
    def check_host(path):
        assert path!=host and path.read_bytes()==b'new host'
        if failure=='broken_host':
            raise RuntimeError('host cannot launch')
    monkeypatch.setattr(updates,'_check_host',check_host)
    if failure=='replace':
        real_replace=updates.os.replace
        def fail_second_replace(source,dest):
            if dest==target:
                assert host.read_bytes()==b'new host'
                raise PermissionError()
            real_replace(source,dest)
        monkeypatch.setattr(updates.os,'replace',fail_second_replace)
    if failure:
        with pytest.raises(PermissionError if failure=='replace' else RuntimeError):
            setup.install_codex('latest')
        assert target.read_bytes()==b'old version'
        assert host.read_bytes()==b'old host'
    else:
        setup.install_codex('latest')
        assert target.read_bytes()==body
        assert host.read_bytes()==b'new host'
    assert set(target.parent.iterdir())=={target,host}


@pytest.fixture
def auto_update(monkeypatch,tmp_path):
    monkeypatch.setenv('GPT_ENABLED','true')
    monkeypatch.setenv('GPT_CODEX_AUTO_UPDATE','true')
    monkeypatch.setattr(updates,'PRIVATE_DIR',tmp_path)
    target=updates._target()
    target.parent.mkdir()
    target.write_bytes(b'old')
    updates._host(target).write_bytes(b'old host')
    monkeypatch.setenv('GPT_CODEX_COMMAND',str(target))
    monkeypatch.setattr(updates,'_installed',Mock(return_value='0.99.0'))
    monkeypatch.setattr(updates,'ensure_proxy',Mock())
    monkeypatch.setattr(updates,'_client',lambda:httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503))))
    monkeypatch.setattr(updates,'_metadata',Mock(return_value={'version':'0.180.0'}))
    monkeypatch.setattr(updates,'_install',Mock())
    return target


def test_only_checks_once_per_day_even_across_restarts(auto_update):
    assert updates.check_once()==updates.DAY
    assert 0<updates.check_once()<=updates.DAY
    updates._metadata.assert_called_once()
    updates.ensure_proxy.assert_called_once()
    updates._install.assert_called_once()
    assert updates._install.call_args.args[1]=='0.180.0'
    marker=updates.PRIVATE_DIR/'codex-update.checked'
    updates.os.utime(marker,(0,0))
    updates.check_once()
    assert updates._metadata.call_count==2


@pytest.mark.parametrize('current',['0.180.0','0.181.0','1.0.0'])
def test_daily_check_never_reinstalls_or_downgrades(auto_update,current):
    updates._installed.return_value=current
    updates.check_once()
    updates._install.assert_not_called()


def test_daily_check_repairs_missing_web_search_host(auto_update):
    updates._installed.return_value='0.180.0'
    updates._host(auto_update).unlink()
    updates.check_once()
    updates._install.assert_called_once()


@pytest.mark.parametrize('setting',['GPT_ENABLED','GPT_CODEX_AUTO_UPDATE','GPT_CODEX_COMMAND'])
def test_daily_check_skips_disabled_and_external_codex(monkeypatch,auto_update,setting):
    monkeypatch.setenv(setting,'codex' if setting=='GPT_CODEX_COMMAND' else 'false')
    updates.check_once()
    updates.ensure_proxy.assert_not_called()
    updates._metadata.assert_not_called()


def test_daily_check_network_failure_keeps_old_binary_and_does_not_retry_on_restart(auto_update):
    updates._metadata.side_effect=httpx.ConnectError('offline')
    with pytest.raises(httpx.ConnectError):
        updates.check_once()
    updates.check_once()
    updates._metadata.assert_called_once()
    assert auto_update.read_bytes()==b'old'


def test_daily_update_has_one_background_task_and_survives_failure(monkeypatch,auto_update):
    async def run():
        started=asyncio.Event()
        async def thread(func):
            assert func is updates.check_once
            started.set()
            raise RuntimeError('offline')
        monkeypatch.setattr(updates.asyncio,'to_thread',thread)
        task=updates.start()
        assert task is updates.start() and not started.is_set()
        await started.wait()
        assert not task.done()
        await updates.stop()
        assert task.cancelled() and updates._task is None
    asyncio.run(run())
