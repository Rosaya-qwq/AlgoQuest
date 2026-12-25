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

from bot.services import ai_router,group_config,search_assets,web_search


def png(color='red'):
    stream=io.BytesIO();Image.new('RGB',(128,128),color).save(stream,format='PNG');return stream.getvalue()


def answer():
    return json.dumps({'answer':'真实搜索摘要 $a<b$','sources':[{'title':'来源','url':'https://example.com/page'}],
                       'image_urls':['https://example.com/photo.jpg']},ensure_ascii=False)


def test_search_passes_text_and_images_to_gpt_then_uses_actual_retrieval(monkeypatch):
    monkeypatch.setenv('GPT_ENABLED','true')
    normalized=('data:image/jpeg;base64,fixture',)
    monkeypatch.setattr(web_search,'input_images',AsyncMock(return_value=normalized))
    route=AsyncMock(side_effect=['{"query":"图片关键词"}',answer()]);monkeypatch.setattr(ai_router,'route_completion',route)
    retrieve=AsyncMock(return_value=[{'url':'https://example.com/page','content':'真实网页资料'}]);monkeypatch.setattr(web_search,'_search_pages',retrieve)
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    reply=asyncio.run(web_search.search_web('图片里是什么',('https://example.com/user.png',)))
    assert reply.model=='gpt-6.3-astra' and reply.image_urls==('https://example.com/photo.jpg',)
    assert route.await_args.kwargs['kind']=='search'
    assert route.await_args.kwargs['images']==normalized
    assert '图片里是什么' in route.await_args.kwargs['prompt']
    assert '真实网页资料' in route.await_args.kwargs['prompt']
    assert retrieve.await_args_list[0].args==('图片关键词',)


def test_gpt_unavailable_falls_back_to_real_dpsk_search_with_the_same_images(monkeypatch):
    monkeypatch.setenv('GPT_ENABLED','false');monkeypatch.setenv('DEEPSEEK_API_KEY','offline-test')
    monkeypatch.setattr(web_search,'input_images',AsyncMock(return_value=('data:image/jpeg;base64,fixture',)))
    calls=[]
    def handle(request):
        payload=json.loads(request.content);calls.append((request.url.path,payload))
        if request.url.path.endswith('/tools/search'):
            return httpx.Response(200,json={'results':[{'title':'来源','url':'https://example.com/page','content':'检索结果正文'}]})
        count=sum(path.endswith('/chat/completions') for path,_ in calls)
        text='{"query":"图片识别关键词"}' if count==1 else answer()
        return httpx.Response(200,json={'choices':[{'message':{'content':text}}]})
    real=httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    reply=asyncio.run(web_search.search_web('解释附图',('image',)))
    assert reply.text.startswith('真实搜索')
    assert any(path.endswith('/tools/search') and body['query']=='图片识别关键词' for path,body in calls)
    for path,body in calls:
        if path.endswith('/chat/completions'):
            assert body['messages'][1]['content'][1]['image_url']['url']=='data:image/jpeg;base64,fixture'


def test_bad_gpt_answer_uses_dpsk_instead_of_claiming_search_success(monkeypatch):
    monkeypatch.setenv('GPT_ENABLED','true')
    monkeypatch.setattr(web_search,'_search_pages',AsyncMock(return_value=[]))
    monkeypatch.setattr(ai_router,'route_completion',AsyncMock(return_value='{"not_an_answer":true}'))
    monkeypatch.setattr(ai_router,'model_used',lambda:'gpt-6.3-astra')
    fallback=AsyncMock(return_value=answer());monkeypatch.setattr(web_search,'_dpsk_chat',fallback)
    result=asyncio.run(web_search.search_web('搜索'))
    fallback.assert_awaited_once();assert result.text.startswith('真实搜索')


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
    monkeypatch.setattr(web_search,'fetch_public',fetch)
    reply=web_search.SearchReply('text',image_urls=tuple('https://example.com/'+str(i) for i in range(7)))
    result=asyncio.run(web_search.collect_images(reply))
    assert len(result)==5 and all(row.data.startswith(b'\xff\xd8') for row in result)


def test_source_page_images_use_real_metadata_and_reject_private_urls():
    resource=search_assets.Resource('https://example.com/a','text/html',b'<meta property="og:image" content="/photo.jpg"><img src="http://localhost/private"><img src="/logo.png">')
    assert web_search._page_images(resource)==['https://example.com/photo.jpg']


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
    monkeypatch.setattr(web_search,'collect_relevant_images',AsyncMock(return_value=[web_search.SearchImage(png(),'https://example.com/'+str(i)) for i in range(5)]))
    async def select(reply,images):return images
    monkeypatch.setattr(web_search,'select_images',select)
    paths=[]
    async def render(reply,path):path.write_bytes(png());paths.append(path);return path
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


def test_image_selection_checks_real_pixels_and_filters_non_integer_indices(monkeypatch):
    images=[web_search.SearchImage(png(color),'https://example.com/'+color) for color in ['red','blue','green']]
    route=AsyncMock(return_value='{"selected":[2,2,true,99]}');monkeypatch.setattr(ai_router,'route_completion',route)
    selected=asyncio.run(web_search.select_images(web_search.SearchReply('玫瑰照片',question='找红玫瑰'),images))
    assert selected==[images[1]]
    assert len(route.await_args.kwargs['images'])==3
    assert all(url.startswith('data:image/jpeg;base64,') for url in route.await_args.kwargs['images'])


def test_search_render_numbers_sources_and_uses_shared_html_renderer(monkeypatch,tmp_path):
    render=AsyncMock();monkeypatch.setattr(web_search,'render_html_to_png',render)
    reply=web_search.SearchReply('简短回答',sources=(web_search.SearchSource('A','https://example.com/a'),web_search.SearchSource('B','https://example.com/b')))
    assert asyncio.run(web_search.render_search_image(reply,tmp_path/'answer.png'))==tmp_path/'answer.png'
    document=render.await_args.args[0]
    assert '[1] A' in document and '[2] B' in document and '<div class="footer">' not in document


def test_image_collection_continues_after_filtering_out_irrelevant_candidates(monkeypatch):
    async def candidates(reply):
        for i in range(15):yield web_search.SearchImage(b'fixture',str(i))
    selected=AsyncMock(side_effect=lambda reply,batch:batch[:1] if batch[0].source_url=='0' else batch[:4])
    monkeypatch.setattr(web_search,'_candidate_images',candidates)
    monkeypatch.setattr(web_search,'select_images',selected)
    images=asyncio.run(web_search.collect_relevant_images(web_search.SearchReply('test')))
    assert len(images)==5 and selected.await_count==2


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
