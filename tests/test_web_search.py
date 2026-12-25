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


def event(private=False,uid=10001,images=()):
    message=Message('/search question')+Message([MessageSegment.image(value) for value in images])
    values=dict(time=1,self_id=10000,post_type='message',message_type='private' if private else 'group',
        sub_type='friend' if private else 'normal',user_id=uid,message_id=1,message=message,raw_message=str(message),font=0,sender={'user_id':uid,'nickname':'User'})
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
    mod=importlib.import_module('bot.plugins.web_search');monkeypatch.setattr(mod,'_active',set())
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
    assert paths and not paths[0].exists() and not mod._active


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
    asyncio.run(run());assert not mod._active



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
    assert payload['web_search_options']['search_context_size']=='high'
    assert payload['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/')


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
