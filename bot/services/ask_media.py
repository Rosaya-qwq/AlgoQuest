"""Read bounded user media and validate AI-selected attachments, without crawling."""
from __future__ import annotations

import asyncio
import base64
from contextlib import suppress
from dataclasses import dataclass
import io
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

from PIL import Image

from bot.services.search_assets import DownloadTooLarge, MAX_IMAGES, fetch_public, normalize_image


def limit(name: str, default: int, maximum: int) -> int:
    try:
        return min(maximum, max(1, int(os.getenv(name, str(default)))))
    except ValueError:
        return default


def video_bytes() -> int:
    return limit('ASK_VIDEO_MAX_MB', 50, 200) * 1024 * 1024


def gif_bytes() -> int:
    return limit('ASK_GIF_MAX_MB', 20, 50) * 1024 * 1024


@dataclass(frozen=True)
class MediaAsset:
    data: bytes
    kind: str


async def _download(url: str, maximum: int, kind: str) -> bytes:
    try:
        async with asyncio.timeout(45):
            return (await fetch_public(url, maximum=maximum)).data
    except DownloadTooLarge as exc:
        raise ValueError(f'这个{kind}超过{maximum//1024//1024}MB了，压小一点再发吧。') from exc
    except TimeoutError as exc:
        raise ValueError(f'这个{kind}没下载下来，可能太大或链接太慢，换个小一点的附件再试。') from exc


def _gif_frames(raw: bytes) -> list[bytes]:
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format != 'GIF':
                return [normalize_image(raw)]
            count = image.n_frames
            if image.width * image.height > 25_000_000 or count > 1000:
                raise ValueError('这个GIF太大或帧数太多了，压小一点再发吧。')
            wanted = min(count, limit('ASK_MEDIA_MAX_FRAMES', 8, 16))
            indices = list(dict.fromkeys(round(i*(count-1)/max(1, wanted-1)) for i in range(wanted)))
            frames = []
            for index in indices:
                image.seek(index)
                frame = image.convert('RGB')
                frame.thumbnail((1280, 1280))
                stream = io.BytesIO()
                frame.save(stream, format='JPEG', quality=85)
                frame.close()
                frames.append(stream.getvalue())
            return frames
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError('这个GIF没读出来，换个文件再试一下。') from exc


def preview_image(raw: bytes) -> bytes:
    return _gif_frames(raw)[0]


async def _run(*args: str, timeout: int = 35) -> bytes:
    process = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with asyncio.timeout(timeout):
            output, _ = await process.communicate()
        if process.returncode:
            raise ValueError('这个视频没解析出来，试一下普通MP4格式吧。')
        return output
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


async def _video_info(path: Path) -> dict:
    with path.open('rb') as stream:
        magic = stream.read(16)
    if not (magic[4:8] == b'ftyp' or magic.startswith((b'\x1aE\xdf\xa3', b'FLV', b'OggS')) or magic.startswith(b'RIFF') and magic[8:12] == b'AVI '):
        raise ValueError('这个附件不是能读取的视频，试一下普通MP4格式吧。')
    executable = shutil.which('ffprobe')
    if not executable:
        raise ValueError('视频解析还没配好，先用图片或GIF吧，超管需要安装FFmpeg。')
    try:
        info = json.loads(await _run(executable, '-v', 'error', '-protocol_whitelist', 'file,pipe',
            '-show_entries', 'format=duration,format_name:stream=codec_type,width,height', '-of', 'json', str(path)))
        duration = float(info['format']['duration'])
        streams = info.get('streams', [])
        if not math.isfinite(duration) or duration <= 0 or not any(s.get('codec_type') == 'video' for s in streams):
            raise ValueError('这个附件不是能读取的视频。')
        maximum = limit('ASK_VIDEO_MAX_SECONDS', 300, 1800)
        if duration > maximum:
            raise ValueError(f'这个视频有{math.ceil(duration)}秒，超过{maximum}秒了，截短一点再发吧。')
        if any(int(s.get('width') or 0)*int(s.get('height') or 0)>25_000_000 for s in streams):
            raise ValueError('这个视频分辨率太高了，压小一点再发吧。')
        return {'duration': duration, 'audio': any(s.get('codec_type') == 'audio' for s in streams)}
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError('这个视频没解析出来，试一下普通MP4格式吧。') from exc


async def _video_frames(raw: bytes) -> tuple[list[bytes], str]:
    executable = shutil.which('ffmpeg')
    if not executable:
        raise ValueError('视频解析还没配好，先用图片或GIF吧，超管需要安装FFmpeg。')
    with tempfile.TemporaryDirectory(prefix='aq-ask-video-') as temporary:
        root = Path(temporary)
        path = root/'input.bin'
        path.write_bytes(raw)
        info = await _video_info(path)
        count = limit('ASK_MEDIA_MAX_FRAMES', 8, 16)
        await _run(executable, '-v', 'error', '-nostdin', '-threads', '1', '-filter_threads', '1',
            '-protocol_whitelist', 'file,pipe', '-i', str(path), '-an',
            '-vf', f"fps={count/info['duration']},scale=960:960:force_original_aspect_ratio=decrease",
            '-frames:v', str(count), str(root/'frame-%02d.jpg'))
        frames = [p.read_bytes() for p in sorted(root.glob('frame-*.jpg'))]
        if not frames:
            raise ValueError('这个视频没读到画面，换个文件再试一下。')
        note = f"视频时长{info['duration']:.1f}秒，按时间顺序均匀抽取{len(frames)}帧，只能根据这些画面判断。"
        note += '含音轨，但本次未读取音频，不能推断声音内容。' if info['audio'] else '无音轨。'
        return frames, note


async def read_media(images: tuple[str, ...], media: tuple[tuple[str, str], ...]) -> tuple[tuple[str, ...], str]:
    entries = list(dict.fromkeys([*(('image', u) for u in images), *media]))
    if len(entries) > MAX_IMAGES:
        raise ValueError('一次最多读5个附件，分开发一下吧。')
    frames, notes = [], []
    for number, (kind, url) in enumerate(entries, 1):
        if kind == 'video':
            raw = await _download(url, video_bytes(), '视频')
            try:
                selected, note = await _video_frames(raw)
            except TimeoutError as exc:
                raise ValueError('这个视频解析超时了，截短或压小一点再发吧。') from exc
        else:
            if url.startswith(('base64://', 'data:image/')):
                if len(url) > gif_bytes()*4//3+200:
                    raise ValueError('这个图片或GIF太大了，压小一点再发吧。')
                try:
                    raw = base64.b64decode(url[9:] if url.startswith('base64://') else url.partition(',')[2], validate=True)
                except ValueError as exc:
                    raise ValueError('这个图片的数据没读出来，换个文件再试一下。') from exc
            else:
                raw = await _download(url, gif_bytes(), '图片或GIF')
            selected = await asyncio.to_thread(_gif_frames, raw)
            note = f'GIF按时间顺序抽取{len(selected)}帧。' if raw.startswith((b'GIF87a', b'GIF89a')) else '静态图片。'
        if len(frames)+len(selected) > 24:
            raise ValueError('这些附件的画面有点多，一次少发几个吧。')
        frames.extend('data:image/jpeg;base64,'+base64.b64encode(frame).decode('ascii') for frame in selected)
        notes.append(f'附件{number}：{note}')
    return tuple(frames), '\n'.join(notes)


async def download_attachment(kind: str, url: str, cache: dict[str, bytes]) -> MediaAsset:
    maximum = video_bytes() if kind == 'video' else gif_bytes() if kind == 'gif' else 5*1024*1024
    raw = cache.get(url)
    if raw is None:
        raw = await _download(url, maximum, '视频' if kind == 'video' else '附件')
    if len(raw) > maximum:
        raise ValueError('附件太大。')
    if kind == 'video':
        with tempfile.TemporaryDirectory(prefix='aq-ask-output-') as temporary:
            path = Path(temporary)/'video.bin'
            path.write_bytes(raw)
            await _video_info(path)
        return MediaAsset(raw, 'video')
    if raw.startswith((b'GIF87a', b'GIF89a')):
        await asyncio.to_thread(_gif_frames, raw)
        return MediaAsset(raw, 'gif')
    return MediaAsset(await asyncio.to_thread(normalize_image, raw), 'image')
