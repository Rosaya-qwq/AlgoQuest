import asyncio,json
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image,ImageDraw

from bot.services.deepseek import _build_solution_brief_prompt
from bot.services.html_render import build_html,render_html_to_png
from bot.services.problem_random import _restore_image_data,_blocks_to_plain_text,ProblemImageRenderer
from bot.services.paths import PROJECT_ROOT


def test_inline_formula_images_are_restored_in_paragraphs_and_notes_in_order():
    blocks=[{'type':'paragraph','text':'等概率为 [IMG]。'},
        {'type':'note','blocks':[{'type':'list_item','text':'概率 [IMG] × [IMG]。'}]}]
    images=[{'type':'image','data_uri':'data:image/png;base64,'+s} for s in ['AAAA','BBBB','CCCC']]
    restored=_restore_image_data(blocks,images)
    doc=build_html(title='题目',blocks=restored)
    assert '[IMG]' not in doc and doc.count('class="inline-illustration"')==3
    assert doc.index('AAAA')<doc.index('BBBB')<doc.index('CCCC')
    plain=_blocks_to_plain_text(restored)
    assert 'data:image' not in plain and plain.count('[image]')==3
    assert blocks[0]['text']=='等概率为 [IMG]。'
    with pytest.raises(ValueError):_restore_image_data(blocks,images[:2])
    with pytest.raises(ValueError):_restore_image_data([{'type':'paragraph','text':'占位符丢失'}],images)


def test_blank_footer_is_absent_and_math_is_html_escaped():
    doc=build_html(title='题目',blocks=[{'type':'paragraph','text':r'$a<b<c$，$x\mathbin{\&}y$。'}])
    assert '<div class="footer">' not in doc
    assert '$a&lt;b&lt;c$' in doc and r'$x\mathbin{\&amp;}y$' in doc
    assert '<div class="footer">保留其他文档页脚</div>' in build_html(title='其他',blocks=[],footer_text='保留其他文档页脚')


def test_legacy_statement_renderer_never_draws_model_footer(monkeypatch,tmp_path):
    renderer=ProblemImageRenderer('题目','难度','Statement',obfuscation_note='deepseek-flash')
    observed=[]
    original=ImageDraw.ImageDraw.text
    def text(self,xy,value,*args,**kw):
        observed.append(value);return original(self,xy,value,*args,**kw)
    monkeypatch.setattr(ImageDraw.ImageDraw,'text',text)
    renderer.render([{'type':'paragraph','text':'正文'}],tmp_path/'statement.png')
    assert 'deepseek-flash' not in observed and '正文' in ''.join(observed)


def test_solution_prompt_contains_four_matching_code_free_examples():
    corpus=json.loads((PROJECT_ROOT/'source/translation_examples.json').read_text())['examples']
    prompt=_build_solution_brief_prompt({'source':'cf','contest_id':1,'index':'A'},'当前题面唯一标记')
    assert prompt.count('<solution_example index=')==4
    for row in corpus:
        assert row['solution'] in prompt and row['translation'] in prompt
        assert '```' not in row['solution']
        assert all('## '+heading in row['solution'] for heading in ['核心观察','具体做法','为什么可行','复杂度'])
    assert prompt.split('以下是本次唯一需要讲解的题目：',1)[1].count('当前题面唯一标记')==1


def test_real_mathjax_rejects_broken_formula_without_caching_png(tmp_path):
    target=tmp_path/'bad.png'
    with pytest.raises(RuntimeError,match='排版错误'):
        asyncio.run(render_html_to_png(build_html(title='公式检查',blocks=[{'type':'paragraph','text':r'$\frac{1}$'}]),target))
    assert not target.exists()
