import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.services import ai_router as ai


def limits(primary=20, secondary=40, **extras):
    snapshot = {"limitId": "codex", "primary": {"usedPercent": primary},
                "secondary": {"usedPercent": secondary}, "credits": {"hasCredits": True, "unlimited": True}}
    return {"ordinaryUsageAllowed": True, "rateLimits": snapshot, **extras}


@pytest.mark.parametrize("used,allowed", [(89, True), (90, True), (91, False), (100, False)])
def test_quota_reserve_boundary_checks_both_windows(used, allowed):
    assert ai.parse_quota(limits(used, 0)).permitted is allowed
    assert ai.parse_quota(limits(0, used)).permitted is allowed


@pytest.mark.parametrize("payload", [{}, {"rateLimits": {}}, limits(20, 40, ordinaryUsageAllowed=False),
    limits(float("nan"), 0), limits(-1, 0), limits(True, 0),
    limits(0, 0, rateLimitsByLimitId={"other_model": {"primary": {"usedPercent": 0}}})])
def test_unknown_or_blocked_quota_falls_back_without_credit_override(payload):
    assert not ai.parse_quota(payload).permitted


def test_quota_only_uses_selected_model_bucket_and_blocks_spend_control():
    data = limits(0, 0, rateLimitsByLimitId={"codex": {"primary": {"usedPercent": 95}},
                                          "other": {"primary": {"usedPercent": 0}}})
    assert not ai.parse_quota(data).permitted
    assert not ai.parse_quota(limits(100, 0), minimum=0).permitted
    data = limits()
    data["rateLimits"]["spendControlReached"] = True
    assert not ai.parse_quota(data).permitted


class FakeRPC:
    quota_result = ai.Quota(50, True, "ready")
    output = "GPT answer"
    failed = False
    active = 0
    peak = 0
    calls = []

    async def __aenter__(self):
        type(self).active += 1
        type(self).peak = max(type(self).peak, type(self).active)
        return self

    async def __aexit__(self, *_):
        type(self).active -= 1

    async def quota(self):
        return self.quota_result

    async def complete(self, **kwargs):
        type(self).calls.append(kwargs)
        await asyncio.sleep(0)
        if self.failed:
            raise ai.CodexFailure("test_failure")
        return self.output


@pytest.fixture
def gpt(monkeypatch):
    monkeypatch.setenv("GPT_ENABLED", "true")
    monkeypatch.setattr(ai, "CodexRPC", FakeRPC)
    monkeypatch.setattr(FakeRPC, "calls", [])
    monkeypatch.setattr(FakeRPC, "active", 0)
    monkeypatch.setattr(FakeRPC, "peak", 0)
    monkeypatch.setattr(FakeRPC, "failed", False)
    monkeypatch.setattr(FakeRPC, "quota_result", ai.Quota(50, True, "ready"))
    return FakeRPC


@pytest.mark.parametrize("kind", ["judge", "translation", "solution", "difficulty"])
def test_every_ai_kind_prefers_subscription_when_quota_is_sufficient(gpt, kind):
    fallback = AsyncMock(return_value="DeepSeek")
    result = asyncio.run(ai.route_completion(kind=kind, system="trusted", prompt="content", fallback=fallback))
    assert result == "GPT answer"
    fallback.assert_not_called()
    assert gpt.calls[0]["system"] == "trusted"


def test_disabled_and_insufficient_quota_use_deepseek(gpt, monkeypatch):
    fallback = AsyncMock(return_value="DeepSeek")
    monkeypatch.setenv("GPT_ENABLED", "false")
    assert asyncio.run(ai.route_completion(kind="judge", system="", prompt="", fallback=fallback)) == "DeepSeek"
    assert not gpt.calls
    monkeypatch.setenv("GPT_ENABLED", "true")
    monkeypatch.setattr(gpt, "quota_result", ai.Quota(9, False, "reserve"))
    assert asyncio.run(ai.route_completion(kind="judge", system="", prompt="", fallback=fallback)) == "DeepSeek"
    assert not gpt.calls


def test_gpt_failure_does_not_put_later_requests_in_a_cooldown(gpt, monkeypatch):
    monkeypatch.setattr(gpt, "failed", True)
    fallback = AsyncMock(return_value="DeepSeek")
    async def run():
        assert await ai.route_completion(kind="judge", system="", prompt="", fallback=fallback) == "DeepSeek"
        assert await ai.route_completion(kind="solution", system="", prompt="", fallback=fallback) == "DeepSeek"
    asyncio.run(run())
    assert len(gpt.calls) == 2 and fallback.await_count == 2


def test_shared_route_serializes_subscription_requests_and_checks_quota_each_time(gpt):
    async def run():
        return await asyncio.gather(*[ai.route_completion(kind=kind,system="",prompt="",fallback=AsyncMock())
                                     for kind in ("judge","translation","solution")])
    assert asyncio.run(run()) == ["GPT answer"] * 3
    assert gpt.peak == 1


def test_subscription_child_environment_is_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("GPT_CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("GPT_HTTP_PROXY", "http://127.0.0.1:17898")
    monkeypatch.setenv("HTTP_PROXY", "http://unrelated.invalid:1")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-used")
    monkeypatch.setenv("CODEX_API_KEY", "must-not-be-used")
    env = ai.codex_environment()
    assert env["CODEX_HOME"] == str(tmp_path)
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:17898"
    assert "OPENAI_API_KEY" not in env and "CODEX_API_KEY" not in env
    assert ai.os.environ["HTTP_PROXY"] == "http://unrelated.invalid:1"


def test_project_relative_private_paths_work_from_an_unrelated_cwd(monkeypatch,tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GPT_CODEX_HOME",".private/codex")
    monkeypatch.setenv("GPT_CODEX_COMMAND",".private/bin/codex")
    assert ai.codex_home() == ai.PROJECT_ROOT/".private/codex"
    assert ai.codex_command() == str(ai.PROJECT_ROOT/".private/bin/codex")


def test_rpc_does_not_emit_commentary_as_final_text(monkeypatch):
    rpc = ai.CodexRPC()
    rpc.workspace = SimpleNamespace(name="/tmp/isolated")
    rpc.request = AsyncMock(side_effect=[{"thread":{"id":"t"}}, {"turn":{"id":"u"}}])
    rpc.events = [
        {"method":"item/completed","params":{"threadId":"t","item":{"id":"c","type":"agentMessage","phase":"commentary","text":"secret scratch"}}},
        {"method":"item/completed","params":{"threadId":"t","item":{"id":"a","type":"agentMessage","phase":"final_answer","text":'{"verdict":"ACCEPTED"}'}}},
        {"method":"turn/completed","params":{"threadId":"t","turn":{"id":"u","status":"completed"}}},
    ]
    result = asyncio.run(rpc.complete(system="trusted",prompt="untrusted",json_output=True,model="fixture",effort="low"))
    assert json.loads(result)["verdict"] == "ACCEPTED" and "secret" not in result
    assert rpc.request.call_args_list[0].args[1]["ephemeral"] is True


@pytest.mark.parametrize("item", [{"type":"commandExecution"}, {"type":"mcpToolCall"}])
def test_unexpected_tool_activity_fails_closed(item):
    rpc = ai.CodexRPC()
    rpc.workspace = SimpleNamespace(name="/tmp/isolated")
    rpc.request = AsyncMock(side_effect=[{"thread":{"id":"t"}}, {"turn":{"id":"u"}}])
    rpc.events = [{"method":"item/completed","params":{"threadId":"t","item":item}}]
    with pytest.raises(ai.CodexFailure):
        asyncio.run(rpc.complete(system="",prompt="",json_output=False,model="fixture",effort="low"))


def test_gpt_only_configuration_reaches_translation_and_solution_router(monkeypatch):
    from bot.services import deepseek
    monkeypatch.setenv("GPT_ENABLED", "true")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    monkeypatch.setenv("DEEPSEEK_TRANSLATION_ENABLED", "true")
    route = AsyncMock(return_value="translated text")
    monkeypatch.setattr(ai, "route_completion", route)
    client = deepseek.DeepSeekClient()
    assert client.enabled
    assert asyncio.run(client._chat("translate")) == "translated text"
    assert route.call_args.kwargs["kind"] == "translation"
    assert asyncio.run(deepseek.generate_solution_brief({}, "statement")) == "translated text"
    assert route.call_args.kwargs["kind"] == "solution"


def test_gpt_only_practice_judging_still_uses_subscription(monkeypatch):
    from bot.services import submission
    monkeypatch.setenv("GPT_ENABLED", "true")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    reference = SimpleNamespace(content="trusted reference", url="")
    from bot.services import tutorials
    monkeypatch.setattr(tutorials, "problem_reference", AsyncMock(return_value=reference))
    route = AsyncMock(return_value=json.dumps({"verdict":"ACCEPTED","score":1,"confidence":1,"checks":{}}))
    monkeypatch.setattr(ai, "route_completion", route)
    problem = SimpleNamespace(source="cf",key="fixture",tags=[],tutorial_url="",difficulty="easy")
    review = asyncio.run(submission.review_submission(problem=problem,problem_statement="statement",
        user_solution="solution",profile="practice"))
    assert review.accepted
    assert route.call_args.kwargs["kind"] == "judge" and route.call_args.kwargs["json_output"]
    assert submission._CONTEST_REVIEW_POLICY not in route.call_args.kwargs["system"]


def test_unrated_assessment_uses_same_subscription_route(monkeypatch):
    from bot.services import contest_problems as pools, problem_random as problems
    monkeypatch.setenv("GPT_ENABLED", "true")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(pools, "get_problem_rating", lambda *_:None)
    monkeypatch.setattr(pools, "save_assessment", lambda source,key,rating,reason:rating)
    monkeypatch.setattr(problems, "_fetch_problem_html", AsyncMock(return_value="fixture"))
    monkeypatch.setattr(problems, "_parse_problem_html", lambda *_:([{"type":"paragraph","text":"statement"}], [], [], {}))
    route = AsyncMock(return_value='{"rating":1300,"reason":"content"}')
    monkeypatch.setattr(ai, "route_completion", route)
    ref = problems.ProblemRef(99999,"A","unrated",0,[])
    assert asyncio.run(pools.assess_reference(ref)) == 1300
    assert route.call_args.kwargs["kind"] == "difficulty"


def test_native_rated_problems_never_use_individual_ai_difficulty(monkeypatch):
    from bot.services import contest_problems as pools, problem_random as problems, aq_rating as aq
    route = AsyncMock(side_effect=AssertionError("Source-rated problems must use the formula"))
    monkeypatch.setattr(ai, "route_completion", route)
    first = problems.ProblemRef(99999,"A","first",2800,[],source_rating=2800)
    second = problems.ProblemRef(99998,"B","second",2800,[],source_rating=2800)
    assert asyncio.run(pools.assess_reference(first)) == asyncio.run(pools.assess_reference(second)) == aq.map_source_rating("cf",2800)
    route.assert_not_called()


def test_cancellation_does_not_trigger_a_second_provider(gpt, monkeypatch):
    entered = asyncio.Event()
    async def hang(self, **kwargs):
        entered.set()
        await asyncio.Future()
    monkeypatch.setattr(gpt, "complete", hang)
    fallback = AsyncMock()
    async def run():
        task=asyncio.create_task(ai.route_completion(kind="judge",system="",prompt="",fallback=fallback))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(run())
    fallback.assert_not_called()
    assert gpt.active == 0


def test_missing_bot_login_never_launches_codex_or_consumes_quota(monkeypatch,tmp_path):
    monkeypatch.setenv('GPT_CODEX_HOME',str(tmp_path/'no-login'))
    spawn=AsyncMock(side_effect=AssertionError('Login must be checked before spawning'))
    monkeypatch.setattr(ai.asyncio,'create_subprocess_exec',spawn)
    async def run():
        with pytest.raises(ai.CodexFailure,match='subscription_login_required'):
            async with ai.CodexRPC():pass
    asyncio.run(run())
    spawn.assert_not_awaited()


def test_gpt_practice_judge_keeps_threshold_and_updates_live_queue(gpt,monkeypatch):
    from bot.services import submission,tutorials,judge_queue
    monkeypatch.setenv('DEEPSEEK_API_KEY','')
    monkeypatch.setattr(tutorials,'problem_reference',AsyncMock(return_value=SimpleNamespace(content='',url='')))
    monkeypatch.setattr(gpt,'output',json.dumps({'verdict':'ACCEPTED','score':0.4,'confidence':0.4,'checks':{'key_observation':'PASS','implementation_path':'PASS'}}))
    monkeypatch.setattr(judge_queue,'_entries',{})
    token=judge_queue.enter('bot','10001','codeforces easy')
    problem=SimpleNamespace(source='cf',key='fixture',tags=[],tutorial_url='',difficulty='easy')
    async def run():
        with judge_queue.bind(token):
            result=await submission.review_submission(problem=problem,problem_statement='statement',user_solution='observation and path',profile='practice')
        assert result.accepted and judge_queue.snapshot('bot')[0].state=='判题中'
    asyncio.run(run())
    judge_queue.leave(token)


@pytest.mark.parametrize('kind,profile,expected_model,expected_effort',[
    ('translation','practice','gpt-6.1-sol','medium'),
    ('solution','practice','gpt-6.1-sol','high'),
    ('difficulty','practice','gpt-6.1-sol','medium'),
    ('judge','practice','gpt-6.1-sol','high'),
    ('judge','contest','gpt-6.1-terra','medium'),
])
def test_task_specific_61_model_and_reasoning_reaches_codex(gpt,monkeypatch,kind,profile,expected_model,expected_effort):
    monkeypatch.setenv('GPT_MODEL','gpt-6.1-sol')
    monkeypatch.setenv('GPT_CONTEST_MODEL','gpt-6.1-terra')
    monkeypatch.setenv('GPT_REASONING_EFFORT','medium')
    monkeypatch.setenv('GPT_JUDGE_REASONING_EFFORT','high')
    monkeypatch.setenv('GPT_SOLUTION_REASONING_EFFORT','high')
    monkeypatch.setenv('GPT_CONTEST_REASONING_EFFORT','medium')
    fallback=AsyncMock(side_effect=AssertionError('Should use available subscription'))
    assert asyncio.run(ai.route_completion(kind=kind,profile=profile,system='policy',prompt='content',fallback=fallback))=='GPT answer'
    assert gpt.calls[0]['model']==expected_model and gpt.calls[0]['effort']==expected_effort
    assert ai.model_for_task(kind,profile)==expected_model


def test_default_model_and_effort_are_astra63_xhigh_for_all_tasks(monkeypatch):
    monkeypatch.delenv('GPT_MODEL',raising=False)
    monkeypatch.delenv('GPT_CONTEST_MODEL',raising=False)
    for key in ['GPT_REASONING_EFFORT','GPT_CONTEST_REASONING_EFFORT','GPT_JUDGE_REASONING_EFFORT','GPT_SOLUTION_REASONING_EFFORT']:
        monkeypatch.delenv(key,raising=False)
    for kind in ['judge','solution','translation','difficulty','search']:
        for profile in ['practice','contest']:
            assert ai.model_for_task(kind,profile)=='gpt-6.3-astra'
            assert ai.effort_for_task(kind,profile)=='xhigh'


def test_search_attaches_images_without_enabling_codex_local_or_web_tools():
    rpc=ai.CodexRPC();rpc.workspace=SimpleNamespace(name='/tmp/isolated')
    rpc.request=AsyncMock(side_effect=[{'thread':{'id':'t'}},{'turn':{'id':'u'}}])
    rpc.events=[
        {'method':'item/completed','params':{'threadId':'t','item':{'id':'final','type':'agentMessage','text':'{"answer":"found"}'}}},
        {'method':'turn/completed','params':{'threadId':'t','turn':{'id':'u','status':'completed'}}},
    ]
    assert asyncio.run(rpc.complete(system='policy',prompt='question',json_output=True,model='gpt-6.3-astra',effort='xhigh',images=('data:image/jpeg;base64,AAAA',)))=='{"answer":"found"}'
    thread=rpc.request.call_args_list[0].args[1]
    assert thread['sandbox']=='read-only' and '不执行命令' in thread['baseInstructions']
    assert rpc.request.call_args_list[1].args[1]['input'][1]=={'type':'image','url':'data:image/jpeg;base64,AAAA'}


@pytest.mark.parametrize('kind',['judge','translation','solution','difficulty'])
def test_other_ai_tasks_cannot_enable_search_or_attach_images(kind):
    with pytest.raises(ValueError):
        asyncio.run(ai.route_completion(kind=kind,system='',prompt='',fallback=AsyncMock(),images=('data:image/jpeg;base64,AAAA',)))
    with pytest.raises(ValueError):
        asyncio.run(ai.route_completion(kind=kind,system='',prompt='',fallback=AsyncMock(),web_search=True))


def test_native_web_events_are_allowed_only_in_question_threads():
    rpc=ai.CodexRPC(web_search=True);rpc.workspace=SimpleNamespace(name='/tmp/isolated')
    rpc.request=AsyncMock(side_effect=[{'thread':{'id':'t'}},{'turn':{'id':'u'}}])
    rpc.events=[
        {'method':'item/completed','params':{'threadId':'t','item':{'id':'web','type':'webSearch','action':{'type':'search','query':'question'}}}},
        {'method':'item/completed','params':{'threadId':'t','item':{'id':'final','type':'agentMessage','text':'{"answer":"found"}'}}},
        {'method':'turn/completed','params':{'threadId':'t','turn':{'id':'u','status':'completed'}}},
    ]
    assert asyncio.run(rpc.complete(system='policy',prompt='question',json_output=True,model='gpt-6.3-astra',effort='xhigh'))=='{"answer":"found"}'
    assert rpc.web_search_calls==1
    config=rpc.request.call_args_list[0].args[1]
    assert config['config']['web_search']=='live' and config['sandbox']=='read-only'
    assert config['config']['tools']['web_search']['context_size']=='high'


def test_contest_defaults_to_gpt_without_flash_first(gpt,monkeypatch):
    from bot.services import submission,tutorials
    monkeypatch.delenv('CONTEST_FLASH_FIRST_ENABLED',raising=False)
    monkeypatch.setattr(tutorials,'problem_reference',AsyncMock(return_value=SimpleNamespace(content='',url='')))
    flash=AsyncMock(side_effect=AssertionError('Contest must try GPT first'))
    monkeypatch.setattr(submission,'_deepseek_chat_for_submission',flash)
    monkeypatch.setattr(gpt,'output',json.dumps({'verdict':'ACCEPTED','score':0.3,'confidence':0.3,'checks':{'key_observation':'PASS','implementation_path':'PASS'}}))
    problem=SimpleNamespace(source='cf',key='fixture',tags=[],tutorial_url='',difficulty='easy')
    result=asyncio.run(submission.review_submission(problem=problem,problem_statement='statement',user_solution='key observation and path',profile='contest'))
    assert result.accepted and len(gpt.calls)==1
    flash.assert_not_awaited()
