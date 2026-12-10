import json
import os
import sys
from unittest.mock import Mock

import pytest

from scripts import ai_setup as setup


@pytest.fixture
def private_proxy(monkeypatch, tmp_path):
    monkeypatch.setattr(setup, "PRIVATE_DIR", tmp_path)
    node = tmp_path / "private-node.json"
    node.write_text(json.dumps({"name":"fixture","type":"trojan","server":"example.invalid",
                                "port":443,"password":"synthetic-node-secret"}))
    monkeypatch.setenv("AI_PROXY_NODE_FILE", str(node))
    monkeypatch.setenv("AI_PROXY_COMMAND", "/fixture/mihomo")
    monkeypatch.setenv("GPT_HTTP_PROXY", "http://127.0.0.1:17898")
    return tmp_path


def test_proxy_keeps_secret_out_of_argv_and_binds_only_localhost(private_proxy):
    argv, directory = setup.proxy_command()
    assert "synthetic-node-secret" not in " ".join(argv)
    config = directory / "runtime.json"
    data = json.loads(config.read_text())
    assert len(data["proxies"]) == 1
    assert data["mixed-port"] == 17898 and data["bind-address"] == "127.0.0.1"
    assert not data["allow-lan"] and not data["tun"]["enable"]
    assert "external-controller" not in data
    if os.name != "nt":
        assert config.stat().st_mode & 0o777 == 0o600


def test_full_subscription_is_not_a_valid_single_node(private_proxy):
    node = private_proxy / "private-node.json"
    node.write_text(json.dumps({"proxies":[{"type":"trojan"}]}))
    with pytest.raises(RuntimeError):
        setup.proxy_command()


def test_managed_proxy_refuses_public_bind_address(private_proxy, monkeypatch):
    monkeypatch.setenv("GPT_HTTP_PROXY", "http://0.0.0.0:17898")
    with pytest.raises(RuntimeError):
        setup.proxy_command()


def test_project_relative_proxy_paths_do_not_depend_on_shell_cwd(private_proxy,monkeypatch):
    from bot.services import ai_router
    monkeypatch.setattr(ai_router,"PROJECT_ROOT",private_proxy)
    monkeypatch.chdir(private_proxy.parent)
    monkeypatch.setenv("AI_PROXY_NODE_FILE","private-node.json")
    monkeypatch.setenv("AI_PROXY_COMMAND","bin/mihomo")
    argv,_=setup.proxy_command()
    assert argv[0]==str(private_proxy/"bin/mihomo")


@pytest.mark.skipif(os.name == "nt", reason="Linux /proc command verification")
def test_proxy_stop_never_kills_a_recycled_or_unrelated_pid(private_proxy, monkeypatch):
    directory = private_proxy / "proxy"
    directory.mkdir()
    (directory/"process.json").write_text(json.dumps({"pid":os.getpid(),"command":["unrelated-command"]}))
    kill = Mock()
    monkeypatch.setattr(setup.os,"kill",kill)
    with pytest.raises(RuntimeError,match="another process"):
        setup.stop_proxy()
    kill.assert_not_called()


def test_device_login_uses_isolated_home_and_no_api_key(monkeypatch,tmp_path):
    monkeypatch.setenv("GPT_CODEX_HOME",str(tmp_path/"bot-login"))
    monkeypatch.setenv("GPT_CODEX_COMMAND","fixture-codex")
    monkeypatch.setenv("OPENAI_API_KEY","must-not-use-api-billing")
    monkeypatch.setattr(sys,"argv",["ai_setup","login"])
    call = Mock(return_value=0)
    monkeypatch.setattr(setup.subprocess,"call",call)
    with pytest.raises(SystemExit) as result:
        setup.main()
    assert result.value.code == 0
    assert call.call_args.args[0][:3] == ["fixture-codex","login","--device-auth"]
    assert call.call_args.kwargs["env"]["CODEX_HOME"] == str(tmp_path/"bot-login")
    assert "OPENAI_API_KEY" not in call.call_args.kwargs["env"]
