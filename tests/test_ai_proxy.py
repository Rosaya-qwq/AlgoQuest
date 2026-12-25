import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from bot.services import ai_proxy as proxy


@pytest.fixture
def private_node(monkeypatch,tmp_path):
    monkeypatch.setattr(proxy,'PROJECT_ROOT',tmp_path)
    monkeypatch.setenv('AI_PROXY_AUTOSTART','true')
    monkeypatch.setenv('AI_PROXY_COMMAND','.private/bin/mihomo')
    monkeypatch.setenv('AI_PROXY_NODE_FILE','.private/proxy/node.json')
    monkeypatch.setenv('GPT_HTTP_PROXY','http://127.0.0.1:17898')
    binary=tmp_path/'.private/bin/mihomo';binary.parent.mkdir(parents=True);binary.write_bytes(b'fake')
    node=tmp_path/'.private/proxy/node.json';node.parent.mkdir(parents=True)
    node.write_text(json.dumps({'type':'trojan','server':'example.invalid','port':443,'password':'synthetic-node-secret'}))
    return tmp_path


def test_autostart_disabled_has_no_process_or_filesystem_side_effect(monkeypatch):
    monkeypatch.setenv('AI_PROXY_AUTOSTART','false')
    spawn=Mock(side_effect=AssertionError('Should not launch'))
    monkeypatch.setattr(proxy.subprocess,'Popen',spawn)
    assert proxy.ensure_proxy()=='disabled'
    spawn.assert_not_called()


def test_private_node_is_not_in_argv_and_listener_is_loopback_only(private_node):
    directory=proxy._private_directory()
    argv=proxy._command(17898,directory)
    assert 'synthetic-node-secret' not in ' '.join(argv)
    data=json.loads((directory/'runtime.json').read_text())
    assert data['bind-address']=='127.0.0.1' and not data['allow-lan']
    assert data['mixed-port']==17898 and not data['tun']['enable']
    assert len(data['proxies'])==1 and 'external-controller' not in data
    if os.name!='nt':
        assert directory.stat().st_mode&0o777==0o700
        assert (directory/'runtime.json').stat().st_mode&0o777==0o600


@pytest.mark.parametrize('url',['http://0.0.0.0:17898','http://example.invalid:17898','https://127.0.0.1:17898','http://127.0.0.1:99999'])
def test_managed_proxy_never_exposes_public_listener(private_node,monkeypatch,url):
    monkeypatch.setenv('GPT_HTTP_PROXY',url)
    with pytest.raises(proxy.ProxyFailure,match='loopback'):proxy.ensure_proxy()


def test_full_subscription_is_not_treated_as_one_node(private_node):
    (private_node/'.private/proxy/node.json').write_text(json.dumps({'proxies':[{'type':'trojan'}]}))
    with pytest.raises(proxy.ProxyFailure,match='invalid'):proxy._command(17898,proxy._private_directory())


def test_existing_listener_is_reused_and_never_replaced(private_node,monkeypatch):
    monkeypatch.setattr(proxy,'_listening',lambda *args:True)
    spawn=Mock(side_effect=AssertionError('Do not replace an existing listener'))
    monkeypatch.setattr(proxy.subprocess,'Popen',spawn)
    assert proxy.ensure_proxy()=='reused'
    spawn.assert_not_called()


def test_start_rechecks_after_lock_to_avoid_two_proxy_processes(private_node,monkeypatch):
    monkeypatch.setattr(proxy,'_listening',Mock(side_effect=[False,True]))
    spawn=Mock()
    monkeypatch.setattr(proxy.subprocess,'Popen',spawn)
    assert proxy.ensure_proxy()=='reused'
    spawn.assert_not_called()


def test_missing_listener_starts_one_detached_hidden_process(private_node,monkeypatch):
    monkeypatch.setattr(proxy,'_listening',Mock(side_effect=[False,False,True]))
    process=SimpleNamespace(pid=12345,poll=lambda:None)
    spawn=Mock(return_value=process)
    monkeypatch.setattr(proxy.subprocess,'Popen',spawn)
    assert proxy.ensure_proxy()=='started'
    spawn.assert_called_once()
    argv=spawn.call_args.args[0]
    assert 'synthetic-node-secret' not in ' '.join(argv)
    assert spawn.call_args.kwargs['stdin']==proxy.subprocess.DEVNULL
    if os.name!='nt':assert spawn.call_args.kwargs['start_new_session'] is True
    state=json.loads((private_node/'.private/proxy/process.json').read_text())
    assert state=={'pid':12345,'command':argv}


def test_failed_proxy_does_not_expose_node_contents(private_node,monkeypatch):
    monkeypatch.setattr(proxy,'_listening',lambda *args:False)
    monkeypatch.setattr(proxy.subprocess,'Popen',Mock(return_value=SimpleNamespace(pid=1,poll=lambda:1)))
    with pytest.raises(proxy.ProxyFailure,match='proxy_exited') as error:proxy.ensure_proxy()
    assert 'synthetic-node-secret' not in str(error.value)


def test_service_runs_in_foreground_and_refuses_to_replace_a_listener(private_node,monkeypatch):
    from scripts import ai_setup
    monkeypatch.setattr(proxy,'_listening',Mock(side_effect=[True,False]))
    replace=Mock()
    monkeypatch.setattr(proxy.os,'execv',replace)
    with pytest.raises(proxy.ProxyFailure,match='port_already_in_use'):
        ai_setup.main(['proxy-serve'])
    replace.assert_not_called()
    assert ai_setup.main(['proxy-serve'])==0
    replace.assert_called_once()
    exe,argv=replace.call_args.args
    state=json.loads((private_node/'.private/proxy/process.json').read_text())
    assert exe==argv[0] and state=={'pid':os.getpid(),'command':argv}
    assert 'synthetic-node-secret' not in ' '.join(argv)
