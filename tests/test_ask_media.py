import asyncio
import base64
import io
import shutil
import subprocess
from unittest.mock import AsyncMock

from PIL import Image
import pytest

from bot.services import ask_media, search_assets


def animated_gif():
    frames=[Image.new('RGB',(64,64),color) for color in ('red','green','blue')]
    stream=io.BytesIO()
    frames[0].save(stream,format='GIF',save_all=True,append_images=frames[1:],duration=100,loop=0)
    return stream.getvalue()


def test_gif_input_reads_multiple_ordered_frames_and_output_keeps_animation(monkeypatch):
    monkeypatch.setenv('ASK_MEDIA_MAX_FRAMES','8')
    raw=animated_gif()
    frames,notes=asyncio.run(ask_media.read_media(('base64://'+base64.b64encode(raw).decode(),),()))
    assert len(frames)==3 and 'GIF按时间顺序抽取3帧' in notes
    first=Image.open(io.BytesIO(base64.b64decode(frames[0].split(',')[1]))).getpixel((0,0))
    last=Image.open(io.BytesIO(base64.b64decode(frames[-1].split(',')[1]))).getpixel((0,0))
    assert first[0]>240 and last[2]>240
    asset=asyncio.run(ask_media.download_attachment('gif','https://example.com/a.gif',{'https://example.com/a.gif':raw}))
    assert asset.kind=='gif' and asset.data==raw


def test_oversized_input_video_has_a_specific_error(monkeypatch):
    monkeypatch.setenv('ASK_VIDEO_MAX_MB','50')
    monkeypatch.setattr(ask_media,'fetch_public',AsyncMock(side_effect=search_assets.DownloadTooLarge('too large')))
    with pytest.raises(ValueError,match='视频超过50MB'):
        asyncio.run(ask_media.read_media((),(('video','https://example.com/huge.mp4'),)))


def test_video_rejects_playlists_before_the_decoder_can_open_other_files(tmp_path):
    path=tmp_path/'video.bin';path.write_text('#EXTM3U\nfile:///etc/passwd\n')
    with pytest.raises(ValueError,match='不是能读取的视频'):
        asyncio.run(ask_media._video_info(path))


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg not installed')
def test_actual_video_frames_duration_limits_and_temp_cleanup(monkeypatch,tmp_path):
    monkeypatch.setenv('ASK_VIDEO_MAX_SECONDS','300')
    video=tmp_path/'clip.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=red:s=64x64:r=5:d=2','-c:v','mpeg4','-y',str(video)],check=True)
    monkeypatch.setenv('ASK_MEDIA_MAX_FRAMES','3')
    frames,notes=asyncio.run(ask_media._video_frames(video.read_bytes()))
    assert len(frames)==3 and '2.0秒' in notes and '无音轨' in notes
    monkeypatch.setenv('ASK_VIDEO_MAX_SECONDS','1')
    with pytest.raises(ValueError,match='超过1秒'):
        asyncio.run(ask_media._video_frames(video.read_bytes()))


def test_media_cancellation_kills_the_decoder(monkeypatch):
    class Process:
        returncode=None
        killed=False
        async def communicate(self):await asyncio.Future()
        def kill(self):self.killed=True;self.returncode=-9
        async def wait(self):return self.returncode
    process=Process()
    monkeypatch.setattr(ask_media.asyncio,'create_subprocess_exec',AsyncMock(return_value=process))
    async def run():
        task=asyncio.create_task(ask_media._run('fake-ffmpeg'))
        await asyncio.sleep(0);task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
    asyncio.run(run());assert process.killed
