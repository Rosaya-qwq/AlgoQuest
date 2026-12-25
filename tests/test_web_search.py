import asyncio
import base64
import importlib
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import nonebot
from nonebot.adapters.onebot.v11 import GroupMessageEvent,PrivateMessageEvent,Message,MessageSegment
from nonebot.exception import FinishedException
from PIL import Image
import pytest

from bot.services import ai_router,ask_media,group_config,search_assets,web_search


def png(color='red'):
    stream=io.BytesIO();Image.new('RGB',(128,128),color).save(stream,format='PNG');return stream.getvalue()


def answer():
    return json.dumps({'answer':'真实搜索摘要 $a<b$','sources':[{'title':'来源','url':'https://example.com/page'}],
                       'image_urls':['https://example.com/photo.jpg']},ensure_ascii=False)








def test_answer_filters_internal_links_and_remote_html_images():
    payload={'answer':'说明<img src="http://127.0.0.1/private">','sources':[{'url':'http://127.0.0.1/a'},{'title':'ok','url':'https://example.com'}],
             'image_urls':['http://localhost/a','file:///etc/passwd','https://example.com/a.jpg']}
    result=web_search._parse_reply(json.dumps(payload))
    assert '<img' not in result.text and result.sources[0].title=='ok'
    assert result.image_urls==('https://example.com/a.jpg',)


def test_collects_five_images_skipping_failed_and_duplicate_downloads(monkeypatch):
    async def fetch(url,**kwargs):
        index=int(url.rsplit('/',1)[1])
        if index==1:raise httpx.ConnectError('offline')
        return search_assets.Resource(url,'image/png',png(['red','red','blue','green','yellow','purple','orange'][index]))
    monkeypatch.setattr(ask_media,'fetch_public',fetch)
    reply=web_search.SearchReply('text',image_urls=tuple('https://example.com/'+str(i) for i in range(7)))
    result=asyncio.run(web_search.collect_images(reply))
    assert len(result)==5 and all(row.data.startswith(b'\xff\xd8') for row in result)




def test_public_fetch_pins_dns_and_blocks_redirect_to_private_host(monkeypatch):
    monkeypatch.setattr(search_assets,'_public_address',AsyncMock(return_value='93.184.216.34'))
    requests=[]
    def handle(request):
        requests.append(request);return httpx.Response(302,headers={'location':'http://127.0.0.1/private'})
    real=httpx.AsyncClient
    monkeypatch.setattr(search_assets.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    with pytest.raises(ValueError):asyncio.run(search_assets.fetch_public('https://example.com/image'))
    assert len(requests)==1 and requests[0].url.host=='93.184.216.34'
    assert requests[0].headers['host']=='example.com' and requests[0].extensions['sni_hostname']=='example.com'


def test_data_images_are_normalized_and_deduplicated():
    value='base64://'+base64.b64encode(png()).decode()
    result=asyncio.run(search_assets.input_images((value,value)))
    assert len(result)==1 and result[0].startswith('data:image/jpeg;base64,')
    with pytest.raises(ValueError):asyncio.run(search_assets.input_images(('base64://invalid',)))


def event(private=False,uid=10001,images=(),message_id=1):
    message=Message('/search question')+Message([MessageSegment.image(value) for value in images])
    values=dict(time=1,self_id=10000,post_type='message',message_type='private' if private else 'group',
        sub_type='friend' if private else 'normal',user_id=uid,message_id=message_id,message=message,raw_message=str(message),font=0,sender={'user_id':uid,'nickname':'User'})
    if not private:values['group_id']=20000
    return (PrivateMessageEvent if private else GroupMessageEvent)(**values)


@pytest.fixture
def plugin(monkeypatch,tmp_path):
    try:driver=nonebot.get_driver()
    except ValueError:
        nonebot.init(driver='~fastapi',log_level='WARNING');driver=nonebot.get_driver()
    monkeypatch.setattr(driver.config,'superusers',{'90001'})
    monkeypatch.setattr(group_config,'GROUP_CONFIG_PATH',tmp_path/'groups.json')
    monkeypatch.setattr(group_config,'PRIVATE_CONFIG_PATH',tmp_path/'private.json')
    mod=importlib.import_module('bot.plugins.web_search');monkeypatch.setattr(mod,'_queues',{})
    async def finish(*args):raise FinishedException
    monkeypatch.setattr(mod.search_cmd,'finish',finish)
    monkeypatch.setattr(mod,'quoted_message',AsyncMock(return_value=None))
    monkeypatch.setattr(web_search,'search_web',AsyncMock(return_value=web_search.SearchReply('text')))
    monkeypatch.setattr(web_search,'collect_images',AsyncMock(return_value=[web_search.SearchImage(png(),'https://example.com/'+str(i)) for i in range(5)]))
    paths=[]
    async def render(reply,path,**kwargs):path.write_bytes(png());paths.append(path);return path
    monkeypatch.setattr(web_search,'render_search_image',render)
    return mod,paths


@pytest.mark.parametrize('private',[False,True])
def test_answer_image_is_followed_by_one_forward_of_five_images(plugin,private):
    mod,paths=plugin
    if private:group_config.set_private_config('10001',group_config.GroupConfig(search_enabled=True))
    else:group_config.set_group_config('20000',group_config.GroupConfig(search_enabled=True,mines_enabled=True))
    order=[]
    async def send(*args,**kwargs):order.append('answer')
    async def api(name,**kwargs):order.append(name)
    bot=SimpleNamespace(self_id='10000',send=AsyncMock(side_effect=send),call_api=AsyncMock(side_effect=api))
    with pytest.raises(FinishedException):asyncio.run(mod.handle_search(bot,event(private),Message('question')))
    method='send_private_forward_msg' if private else 'send_group_forward_msg'
    assert order==['answer',method] and bot.send.await_count==1
    nodes=bot.call_api.await_args.kwargs['messages'];assert len(nodes)==5
    assert all(any(segment.type=='image' for segment in Message(node.data['content'])) for node in nodes)
    assert paths and not paths[0].exists() and not mod._queues


def test_direct_and_quoted_images_are_both_forwarded_to_ai(plugin,monkeypatch):
    mod,_=plugin;group_config.set_group_config('20000',group_config.GroupConfig(search_enabled=True))
    monkeypatch.setattr(mod,'quoted_message',AsyncMock(return_value=Message(MessageSegment.image('https://example.com/quoted.png'))))
    bot=SimpleNamespace(self_id='10000',send=AsyncMock(),call_api=AsyncMock())
    with pytest.raises(FinishedException):asyncio.run(mod.handle_search(bot,event(images=('https://example.com/direct.png',)),Message('question')))
    assert web_search.search_web.await_args.args==('question',('https://example.com/direct.png','https://example.com/quoted.png'))


def test_disabled_conversation_cannot_search(plugin):
    mod,_=plugin;bot=SimpleNamespace(self_id='10000',send=AsyncMock(),call_api=AsyncMock())
    with pytest.raises(FinishedException):asyncio.run(mod.handle_search(bot,event(),Message('question')))
    web_search.search_web.assert_not_awaited();bot.call_api.assert_not_awaited()




def test_answer_render_omits_sources_and_uses_shared_html_renderer(monkeypatch,tmp_path):
    render=AsyncMock();monkeypatch.setattr(web_search,'render_html_to_png',render)
    reply=web_search.SearchReply('简短回答',sources=(web_search.SearchSource('A','https://example.com/a'),web_search.SearchSource('B','https://example.com/b')))
    assert asyncio.run(web_search.render_search_image(reply,tmp_path/'answer.png'))==tmp_path/'answer.png'
    document=render.await_args.args[0]
    assert render.await_args.kwargs['fit_content'] is True
    assert '简短回答' in document and '参考来源' not in document and 'https://example.com/' not in document and '<div class="footer">' not in document




def test_cancelled_search_releases_conversation_slot(plugin,monkeypatch):
    mod,_=plugin;group_config.set_group_config('20000',group_config.GroupConfig(search_enabled=True))
    entered=asyncio.Event()
    async def wait(*args):entered.set();await asyncio.Future()
    monkeypatch.setattr(web_search,'search_web',wait)
    bot=SimpleNamespace(self_id='10000',send=AsyncMock(),call_api=AsyncMock())
    async def run():
        task=asyncio.create_task(mod.handle_search(bot,event(),Message('question')))
        await entered.wait();task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
    asyncio.run(run());assert not mod._queues


async def ask(mod, bot, evt, query):
    with pytest.raises(FinishedException):
        await mod.handle_search(bot, evt, Message(query))


@pytest.mark.parametrize('private', [False, True])
def test_ask_waits_silently_until_previous_attachments_are_sent_in_order(plugin, monkeypatch, private):
    mod, paths = plugin
    group_config.set_group_config('20000', group_config.GroupConfig(search_enabled=True))
    group_config.set_private_config('10001', group_config.GroupConfig(search_enabled=True))
    finish = AsyncMock(side_effect=FinishedException)
    monkeypatch.setattr(mod.search_cmd, 'finish', finish)
    sending, release = asyncio.Event(), asyncio.Event()
    order = []

    async def send(evt, message):
        assert message[0].type == 'reply' and int(message[0].data['id']) == evt.message_id
        assert message[1].type == 'image'
        order.append(evt.message_id)

    async def forward(name, **kwargs):
        if not sending.is_set():
            sending.set()
            await release.wait()
        order.append('forward')

    bot = SimpleNamespace(self_id='10000', send=AsyncMock(side_effect=send), call_api=AsyncMock(side_effect=forward))

    async def run():
        tasks = [asyncio.create_task(ask(mod, bot, event(private), 'first'))]
        await sending.wait()
        for i, query in [(2, 'second'), (3, 'third')]:
            evt = event(private, uid=10001 if private else 10000+i, message_id=i)
            tasks.append(asyncio.create_task(ask(mod, bot, evt, query)))
        await asyncio.sleep(0)
        assert order == [1] and web_search.search_web.await_count == 1
        finish.assert_not_awaited()
        assert all(not task.done() for task in tasks)
        release.set()
        await asyncio.gather(*tasks)

    asyncio.run(asyncio.wait_for(run(), 3))
    assert order == [1, 'forward', 2, 'forward', 3, 'forward']
    assert [call.args[0] for call in web_search.search_web.await_args_list] == ['first', 'second', 'third']
    assert finish.await_count == 3 and all(not call.args for call in finish.await_args_list)
    assert not mod._queues and all(not path.exists() for path in paths)


@pytest.mark.parametrize('cancel_first', [False, True])
def test_failed_or_cancelled_ask_unblocks_next_and_other_chats_are_independent(plugin, monkeypatch, cancel_first):
    mod, _ = plugin
    group_config.set_group_config('20000', group_config.GroupConfig(search_enabled=True))
    group_config.set_private_config('10001', group_config.GroupConfig(search_enabled=True))
    started, release = asyncio.Event(), asyncio.Event()
    seen = []

    async def search(query, images):
        seen.append(query)
        if query == 'first':
            started.set()
            await release.wait()
            raise httpx.ReadTimeout('offline')
        return web_search.SearchReply(query)

    monkeypatch.setattr(web_search, 'search_web', search)
    bot = SimpleNamespace(self_id='10000', send=AsyncMock(), call_api=AsyncMock())

    async def run():
        first = asyncio.create_task(ask(mod, bot, event(), 'first'))
        await started.wait()
        cancelled = asyncio.create_task(ask(mod, bot, event(message_id=2), 'cancelled'))
        last = asyncio.create_task(ask(mod, bot, event(message_id=3), 'last'))
        await asyncio.sleep(0)
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        await ask(mod, bot, event(private=True, message_id=4), 'private')
        assert seen == ['first', 'private'] and not last.done()
        if cancel_first:
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        else:
            release.set()
            await first
        await last

    asyncio.run(asyncio.wait_for(run(), 3))
    assert seen == ['first', 'private', 'last'] and not mod._queues
    assert bot.send.await_args.args[0].message_id == 3



def test_ask_sends_question_and_original_image_to_ai_without_server_retrieval(monkeypatch):
    monkeypatch.setattr(ask_media,'read_media',AsyncMock(return_value=(('data:image/jpeg;base64,fixture',),'静态图片。')))
    route=AsyncMock(return_value=answer());monkeypatch.setattr(ai_router,'route_completion',route)
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    monkeypatch.setattr(web_search,'fetch_public',AsyncMock(side_effect=AssertionError('No server search before answering')))
    reply=asyncio.run(web_search.search_web('图片里是什么',('https://example.com/user.png',)))
    assert reply.model=='gpt-6.3-astra'
    assert route.await_count==1 and route.await_args.kwargs['web_search'] is True
    assert route.await_args.kwargs['images']==('data:image/jpeg;base64,fixture',)
    assert '图片里是什么' in route.await_args.kwargs['prompt']
    assert '300块打八折' in route.await_args.kwargs['system']
    web_search.fetch_public.assert_not_awaited()


def test_deepseek_receives_question_images_and_native_search_option_only(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','offline-test')
    calls=[]
    def handle(request):
        calls.append(request);return httpx.Response(200,json={'choices':[{'message':{'content':answer()},'finish_reason':'stop'}]})
    real=httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    result=asyncio.run(web_search._deepseek_answer('问题',('data:image/jpeg;base64,fixture',)))
    assert json.loads(result)['answer'].startswith('真实搜索')
    assert len(calls)==1 and calls[0].url.path.endswith('/chat/completions')
    payload=json.loads(calls[0].content)
    assert payload['tools']==[{'type':'deepseek_web_search'}, {'type':'deepseek_read_url'}]
    assert 'web_search_options' not in payload and 'response_format' not in payload
    assert payload['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/')


@pytest.mark.parametrize('failure', [{'web_unavailable': True}, {'attachments_requested': True}])
def test_gpt_missing_web_or_requested_media_retries_native_deepseek_with_original_input(monkeypatch, failure):
    images = ('data:image/jpeg;base64,fixture',)
    monkeypatch.setattr(ask_media, 'read_media', AsyncMock(return_value=(images, '图片')))
    route = AsyncMock(side_effect=[json.dumps({'answer':'没能核实', **failure}), '{"answer":"整理后的回答"}'])
    monkeypatch.setattr(ai_router, 'route_completion', route)
    monkeypatch.setattr(ai_router, 'model_used', lambda:'gpt-6.3-astra')
    fallback = AsyncMock(return_value=answer())
    monkeypatch.setattr(web_search, '_deepseek_answer', fallback)
    reply = asyncio.run(web_search.search_web('查这张图的出处', ('picture',)))
    fallback.assert_awaited_once()
    assert '查这张图的出处' in fallback.await_args.args[0]
    assert fallback.await_args.args[1] == images
    assert route.await_count == 2 and reply.text == '整理后的回答'
    assert [call.kwargs['web_search'] for call in route.await_args_list] == [True, False]
    assert route.await_args.kwargs['images'] == images
    assert '真实搜索摘要' in route.await_args.kwargs['prompt']
    assert '查这张图的出处' in route.await_args.kwargs['prompt']
    assert reply.image_urls == ('https://example.com/photo.jpg',)


def test_deepseek_native_text_response_and_media_links(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','offline-test')
    def handle(request):
        message = {
            'content': '网页正文\n1. https://example.com/1.jpg\n2. https://example.com/2.gif\n3. https://example.com/3.mp4\n4. http://localhost/private.jpg',
            'server_tool_calls': [{'calls':[{'type':'deepseek_web_search','status':'completed'}]}],
            'annotations': [{'type':'url_citation','url_citation':{'url':'https://example.com/page','title':'官网'}}],
        }
        return httpx.Response(200,json={'choices':[{'message':message,'finish_reason':'stop'}]})
    real = httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    reply = asyncio.run(web_search.search_web('查一下附件'))
    assert reply.text.startswith('网页正文')
    assert [a.kind for a in reply.attachments] == ['image','gif','video']
    assert reply.sources == (web_search.SearchSource('官网','https://example.com/page'),)


def test_gpt_delegates_specific_task_and_only_edits_wording(monkeypatch):
    task = '去主办方官网核实比赛时间并找回放'
    first = json.dumps({'answer':'暂时没查到', 'web_task':task})
    research = json.dumps({
        'answer':'今天晚上八点。\n\n![现场](https://example.com/photo.jpg)',
        'completed_web_calls':2,
        'attachments':[{'type':'video','url':'https://example.com/replay.mp4'},
                       {'type':'gif','url':'https://example.com/replay.gif'}],
        'sources':[{'title':'主办方','url':'https://example.com/page'}],
    })
    final = json.dumps({'answer':'今晚八点。', 'image_urls':['https://example.com/fake.jpg']})
    route = AsyncMock(side_effect=[first,final])
    monkeypatch.setattr(ai_router,'route_completion',route)
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    lookup = AsyncMock(return_value=research)
    monkeypatch.setattr(web_search,'_deepseek_answer',lookup)
    reply = asyncio.run(web_search.search_web('几点开赛？有回放吗？'))
    lookup.assert_awaited_once()
    assert task in lookup.await_args.args[0] and reply.question in lookup.await_args.args[0]
    assert task in route.await_args.kwargs['prompt'] and 'https://example.com/page' in route.await_args.kwargs['prompt']
    assert '已完成联网调用次数": 2' in route.await_args.kwargs['prompt']
    assert reply.text == '今晚八点。' and not reply.web_task
    assert [item.kind for item in web_search._attachments(reply)] == ['video','gif','image']
    assert reply.sources[0].title == '主办方' and 'fake' not in repr(reply)


@pytest.mark.parametrize('bad_final', ['{}', '{"answer":"![图](https://example.com/fake.png)"}',
                                      '{"answer":"继续找","web_task":"再查一次"}', TimeoutError()])
def test_no_recursive_search_or_lost_result_on_bad_synthesis(monkeypatch, bad_final):
    route = AsyncMock(side_effect=['{"answer":"未联网","web_unavailable":true}', bad_final])
    monkeypatch.setattr(ai_router,'route_completion',route)
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    lookup = AsyncMock(return_value=answer())
    monkeypatch.setattr(web_search,'_deepseek_answer',lookup)
    reply = asyncio.run(web_search.search_web('最新版本'))
    assert reply.text.startswith('真实搜索') and reply.image_urls
    assert lookup.await_count == 1 and route.await_count == 2


def test_synthesis_quota_failure_reuses_research_without_charging_twice(monkeypatch):
    monkeypatch.setenv('GPT_ENABLED','true')
    quota = AsyncMock(side_effect=[SimpleNamespace(permitted=True),SimpleNamespace(permitted=False,reason='reserve')])
    complete = AsyncMock(return_value='{"answer":"未联网","web_unavailable":true}')
    monkeypatch.setattr(ai_router.CodexRPC,'__aenter__',AsyncMock())
    monkeypatch.setattr(ai_router.CodexRPC,'quota',quota)
    monkeypatch.setattr(ai_router.CodexRPC,'complete',complete)
    lookup = AsyncMock(return_value=answer())
    monkeypatch.setattr(web_search,'_deepseek_answer',lookup)
    reply = asyncio.run(web_search.search_web('最新版本'))
    assert reply.text.startswith('真实搜索') and reply.model.startswith('deepseek')
    assert quota.await_count == 2 and complete.await_count == lookup.await_count == 1


def test_failed_research_keeps_initial_answer_and_cancellation_propagates(monkeypatch):
    route = AsyncMock(return_value='{"answer":"只知道旧版本","web_unavailable":true}')
    monkeypatch.setattr(ai_router,'route_completion',route)
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    lookup = AsyncMock(side_effect=[httpx.ConnectError('offline'), asyncio.CancelledError()])
    monkeypatch.setattr(web_search,'_deepseek_answer',lookup)
    assert asyncio.run(web_search.search_web('最新版本')).text == '只知道旧版本'
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(web_search.search_web('最新版本'))
    assert lookup.await_count == route.await_count == 2


def test_ordinary_answer_without_search_keeps_gpt_and_no_duplicate_charge(monkeypatch):
    monkeypatch.setattr(ai_router,'route_completion',AsyncMock(return_value='{"answer":"240块。"}'))
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    fallback = AsyncMock()
    monkeypatch.setattr(web_search,'_deepseek_answer',fallback)
    assert asyncio.run(web_search.search_web('300块打八折')).text == '240块。'
    fallback.assert_not_awaited()


def test_malformed_gpt_answer_falls_back_to_deepseek(monkeypatch):
    monkeypatch.setattr(ai_router,'route_completion',AsyncMock(return_value='{"bad":true}'))
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    fallback=AsyncMock(return_value=answer());monkeypatch.setattr(web_search,'_deepseek_answer',fallback)
    reply=asyncio.run(web_search.search_web('问题'))
    assert reply.text.startswith('真实搜索');fallback.assert_awaited_once()


def test_inline_image_positions_and_math_survive_source_removal(monkeypatch,tmp_path):
    fetch=AsyncMock(return_value=search_assets.Resource('https://example.com/figure.png','image/png',png()))
    monkeypatch.setattr(web_search,'fetch_public',fetch)
    render=AsyncMock();monkeypatch.setattr(web_search,'render_html_to_png',render)
    reply=web_search._parse_reply(json.dumps({'answer':'前文[1]\n\n![配图](https://example.com/figure.png)\n\n后文 $[1,2]$，代码`a[1]`。\n\n## 参考来源\n[1] https://example.com/source', 'image_urls':[]},ensure_ascii=False))
    cache={}
    asyncio.run(web_search.render_search_image(reply,tmp_path/'answer.png',image_cache=cache))
    document=render.await_args.args[0]
    assert document.index('前文')<document.index('<img src="data:image/jpeg;base64,')<document.index('后文')
    assert '[1,2]' in document and 'a[1]' in document
    assert '前文[1]' not in document and '参考来源' not in document and '/source' not in document
    assert len(cache)==1
    images=asyncio.run(web_search.collect_images(reply,image_cache=cache))
    assert len(images)==1 and fetch.await_count==1


def test_quoted_video_is_passed_to_ai_reader(plugin,monkeypatch):
    mod,_=plugin;group_config.set_group_config('20000',group_config.GroupConfig(search_enabled=True))
    monkeypatch.setattr(mod,'quoted_message',AsyncMock(return_value=Message(MessageSegment.video('https://example.com/video.mp4'))))
    bot=SimpleNamespace(self_id='10000',send=AsyncMock(),call_api=AsyncMock())
    with pytest.raises(FinishedException):asyncio.run(mod.handle_search(bot,event(),Message('看一下')))
    assert web_search.search_web.await_args.kwargs['media_values']==(('video','https://example.com/video.mp4'),)


def test_gif_and_video_share_one_forward_and_empty_attachments_are_explained(plugin,monkeypatch):
    mod,_=plugin;group_config.set_group_config('20000',group_config.GroupConfig(search_enabled=True))
    monkeypatch.setattr(web_search,'collect_images',AsyncMock(return_value=[web_search.SearchImage(b'GIF89a','https://example.com/a.gif','gif'),web_search.SearchImage(b'video','https://example.com/a.mp4','video')]))
    bot=SimpleNamespace(self_id='10000',send=AsyncMock(),call_api=AsyncMock())
    with pytest.raises(FinishedException):asyncio.run(mod.handle_search(bot,event(),Message('给几个附件')))
    nodes=bot.call_api.await_args.kwargs['messages']
    assert len(nodes)==2 and any(s.type=='video' for s in nodes[1].data['content'])
    assert any(s.type=='image' for s in nodes[0].data['content'])
    bot.call_api.reset_mock();bot.send.reset_mock()
    monkeypatch.setattr(web_search,'collect_images',AsyncMock(return_value=[]))
    with pytest.raises(FinishedException):asyncio.run(mod.handle_search(bot,event(),Message('再问一下')))
    assert '这次没有能发的附件' in str(bot.send.await_args.args[1])
    bot.call_api.assert_not_awaited()


@pytest.mark.parametrize('case',json.loads(web_search.EXAMPLES_PATH.read_text()))
def test_prompt_examples_are_valid_and_grounded_without_real_ai(case):
    reply=web_search._parse_reply(json.dumps(case['response'],ensure_ascii=False))
    assert reply.text and '参考来源' not in reply.text
    assert case['question'] in web_search.system_prompt()
    assert not reply.attachments and not reply.image_urls
