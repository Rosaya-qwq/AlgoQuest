"""Offline checks for the shared translation corpus and provider requests."""
import asyncio
import json
from collections import Counter
from unittest.mock import AsyncMock

import httpx
import pytest

from bot.services import ai_router, deepseek
from bot.services.paths import PROJECT_ROOT


def examples():
    return json.loads((PROJECT_ROOT / 'source/translation_examples.json').read_text())['examples']


def test_reviewed_pairs_preserve_defining_conditions_and_use_shared_sections():
    corpus = examples()
    assert Counter(row['source'] for row in corpus) == {'cf': 2, 'at': 2}
    by_id = {row['problem_id']: row['translation'] for row in corpus}
    assert '重量都必须为正' in by_id['CF4A']
    assert '不一定要一样重' in by_id['CF4A']
    assert '非递减连续子数组' in by_id['CF580A']
    assert '尚未被叫过' in by_id['abc294_d']
    assert '已经被叫过、但尚未来到' in by_id['abc294_d']
    assert '紧邻左侧' in by_id['abc237_d'] and '紧邻右侧' in by_id['abc237_d']
    for row in corpus:
        text = row['translation']
        headings = ['## 题目描述', '## 输入格式', '## 输出格式', '## 数据范围']
        assert [text.index(heading) for heading in headings] == sorted(text.index(heading) for heading in headings)
        assert '样例输入' not in text and '样例输出' not in text
    assert 'Pete' not in by_id['CF4A'] and 'Billy' not in by_id['CF4A']
    assert '劳伦斯' in by_id['CF4A'] and '阿贝尔' in by_id['CF4A']
    assert 'Kefa' not in by_id['CF580A'] and '塞西莉亚' in by_id['CF580A']
    assert '`YES`' in by_id['CF4A'] and '`NO`' in by_id['CF4A']


@pytest.mark.parametrize('provider', ['gpt', 'deepseek'])
def test_both_providers_receive_all_examples_and_only_current_statement_last(monkeypatch, provider):
    monkeypatch.setenv('DEEPSEEK_TRANSLATION_ENABLED', 'true')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'offline-test-key')
    monkeypatch.setenv('GPT_ENABLED', 'true' if provider == 'gpt' else 'false')
    captured = {}
    translated = '## 题目描述\n\n塞西莉亚向劳伦斯询问。\n\n[IMG]\n\n:::note\n输出 `Takahashi`。\n:::'

    class FakeRPC:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def quota(self):
            return ai_router.Quota(50, True, 'ready')

        async def complete(self, **kwargs):
            captured.update(kwargs)
            return translated

    def handle(request):
        payload = json.loads(request.content)
        captured.update(system=payload['messages'][0]['content'], prompt=payload['messages'][1]['content'])
        return httpx.Response(200, json={'choices': [{'message': {'content': translated}}]})

    original_client = httpx.AsyncClient
    monkeypatch.setattr(ai_router, 'CodexRPC', FakeRPC)
    monkeypatch.setattr(deepseek.httpx, 'AsyncClient', lambda **kw: original_client(transport=httpx.MockTransport(handle), **kw))
    blocks = [
        {'type': 'paragraph', 'text': 'Aoki asks Takahashi. Output the literal `Takahashi`.'},
        {'type': 'image', 'text': ''},
        {'type': 'note', 'blocks': [{'type': 'paragraph', 'text': 'Current-note-unique.'}]},
    ]
    client = deepseek.DeepSeekClient()
    if provider == 'gpt':
        client._deepseek_chat = AsyncMock(side_effect=AssertionError('unexpected fallback'))
    result = asyncio.run(client.translate_statement(blocks))
    assert [block['type'] for block in result] == ['heading', 'paragraph', 'image', 'note']
    assert result[-1]['blocks'][0]['text'] == '输出 `Takahashi`。'
    prompt = captured['prompt']
    assert prompt.count('<translation_example index=') == 4
    for row in examples():
        assert row['original'] in prompt and row['translation'] in prompt
    current = prompt.split('下面是本次唯一需要翻译的题面：', 1)[1].strip()
    assert current == deepseek._blocks_to_text(blocks)
    assert prompt.count('Current-note-unique.') == 1
    assert '不要把示例的人物、数值、条件或操作带入本题' in prompt
    assert '输入输出字面量' in captured['system']
    assert '不同人物不能合并' in captured['system']
