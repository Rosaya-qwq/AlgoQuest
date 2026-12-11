import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from bot.services import submission,tutorials,ai_router


def result(verdict='ACCEPTED',score=.9,confidence=.9,**extra):
    return json.dumps({'verdict':verdict,'score':score,'confidence':confidence,
        'checks':{'understanding':'PASS','key_observation':'PASS','implementation_path':'PASS','key_logic':'PASS','complexity':'UNKNOWN'},**extra})


@pytest.fixture
def hybrid(monkeypatch):
    monkeypatch.setenv('CONTEST_FLASH_FIRST_ENABLED','true')
    monkeypatch.setenv('CONTEST_FLASH_MIN_SCORE','0.4')
    monkeypatch.setenv('CONTEST_FLASH_MIN_CONFIDENCE','0.4')
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-only')
    monkeypatch.setattr(tutorials,'problem_reference',AsyncMock(return_value=SimpleNamespace(content='reference',url='')))
    problem=SimpleNamespace(source='cf',key='test',tags=[],tutorial_url='',difficulty='easy')
    async def judge():
        return await submission.review_submission(problem=problem,problem_statement='statement',user_solution='observation and path',profile='contest')
    return judge


def test_flash_threshold_pass_never_starts_gpt_or_quota(hybrid,monkeypatch):
    flash=AsyncMock(return_value=result(score=.4,confidence=.4))
    gpt=AsyncMock(side_effect=AssertionError('A fast pass must not contact GPT'))
    monkeypatch.setattr(submission,'_deepseek_chat_for_submission',flash)
    monkeypatch.setattr(submission,'_chat_for_submission',gpt)
    assert asyncio.run(hybrid()).accepted
    gpt.assert_not_awaited()
    policy=json.loads(flash.call_args.args[0])['review_policy']
    assert policy['min_score']==policy['min_confidence']==.4


@pytest.mark.parametrize('score,confidence',[(.39,.9),(.9,.39),(.3,.3)])
def test_below_fast_gate_gets_independent_gpt_review(hybrid,monkeypatch,score,confidence):
    flash=AsyncMock(return_value=result(score=score,confidence=confidence,issues=['FLASH_PRIVATE_FINDING']))
    gpt=AsyncMock(return_value=result(score=.35,confidence=.35))
    monkeypatch.setattr(submission,'_deepseek_chat_for_submission',flash)
    monkeypatch.setattr(submission,'_chat_for_submission',gpt)
    review=asyncio.run(hybrid())
    assert review.accepted and review.score==.35
    gpt.assert_awaited_once()
    prompt=gpt.call_args.args[0]
    assert 'FLASH_PRIVATE_FINDING' not in prompt
    assert json.loads(prompt)['review_policy']['min_score']==.3
    assert gpt.call_args.kwargs['profile']=='contest'


def test_explicit_core_fail_cannot_fast_pass_despite_high_scores(hybrid,monkeypatch):
    payload=json.loads(result());payload['checks']['key_logic']='FAIL'
    monkeypatch.setattr(submission,'_deepseek_chat_for_submission',AsyncMock(return_value=json.dumps(payload)))
    gpt=AsyncMock(return_value=result('WRONG_ANSWER',.1,.99))
    monkeypatch.setattr(submission,'_chat_for_submission',gpt)
    assert not asyncio.run(hybrid()).accepted
    gpt.assert_awaited_once()


def test_unavailable_gpt_reuses_first_judgement_with_fast_thresholds(hybrid,monkeypatch):
    monkeypatch.setenv('GPT_ENABLED','false')
    flash=AsyncMock(return_value=result(score=.35,confidence=.35))
    monkeypatch.setattr(submission,'_deepseek_chat_for_submission',flash)
    review=asyncio.run(hybrid())
    assert not review.accepted  # Must not reparse at the GPT stage's lower .3 gate.
    flash.assert_awaited_once()  # No duplicate Flash request on GPT fallback.


def test_flash_failure_can_be_rescued_by_gpt(hybrid,monkeypatch):
    monkeypatch.setattr(submission,'_deepseek_chat_for_submission',AsyncMock(side_effect=TimeoutError))
    gpt=AsyncMock(return_value=result())
    monkeypatch.setattr(submission,'_chat_for_submission',gpt)
    assert asyncio.run(hybrid()).accepted
    gpt.assert_awaited_once()


def test_both_providers_unavailable_does_not_invent_a_verdict(hybrid,monkeypatch):
    monkeypatch.setenv('GPT_ENABLED','false')
    monkeypatch.setattr(submission,'_deepseek_chat_for_submission',AsyncMock(side_effect=TimeoutError))
    with pytest.raises(RuntimeError,match='暂不可用'):asyncio.run(hybrid())


def test_cancellation_during_fast_stage_does_not_start_gpt(hybrid,monkeypatch):
    gpt=AsyncMock()
    monkeypatch.setattr(submission,'_chat_for_submission',gpt)
    async def run():
        entered=asyncio.Event()
        async def flash(*args,**kwargs):
            entered.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(submission,'_deepseek_chat_for_submission',flash)
        task=asyncio.create_task(hybrid())
        await entered.wait();task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
    asyncio.run(run())
    gpt.assert_not_awaited()
