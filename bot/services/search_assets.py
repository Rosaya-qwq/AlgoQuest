"""Bounded public-web downloads and in-memory image normalization for /search."""
from __future__ import annotations

import asyncio
import base64
import binascii
from dataclasses import dataclass
import io
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx
from PIL import Image, ImageOps

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGES = 5


class DownloadTooLarge(ValueError):
    pass


def public_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 8192 or any(ord(c) < 33 for c in value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username or parts.password:
            return None
        if parts.port not in {None, 80, 443} or parts.hostname.lower().rstrip('.').endswith(('.localhost', '.local', '.internal')) or parts.hostname.lower().rstrip('.') == 'localhost':
            return None
        try:
            if not ipaddress.ip_address(parts.hostname).is_global:
                return None
        except ValueError:
            pass
        return value
    except ValueError:
        return None


async def _public_address(host: str, port: int) -> str:
    records = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM), 5)
    addresses = list(dict.fromkeys(row[4][0] for row in records))
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError('地址不是公共网络地址。')
    return addresses[0]


@dataclass(frozen=True)
class Resource:
    url: str
    mime: str
    data: bytes


async def fetch_public(url: str, *, maximum: int = MAX_IMAGE_BYTES) -> Resource:
    """Resolve every redirect and pin the connection IP while preserving TLS SNI."""
    async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False) as client:
        for _ in range(4):
            if not public_url(url):
                raise ValueError('网页或图片地址无效。')
            parsed = urlsplit(url)
            host = parsed.hostname.encode('idna').decode('ascii')
            port = parsed.port or (443 if parsed.scheme == 'https' else 80)
            address = await _public_address(host, port)
            target = httpx.URL(url).copy_with(host=address)
            authority = ('[' + host + ']') if ':' in host else host
            if parsed.port is not None:
                authority += ':' + str(parsed.port)
            async with client.stream('GET', target, headers={'Host': authority, 'User-Agent': 'AlgoQuestSearch/1.0'}, extensions={'sni_hostname': host}) as response:
                if response.is_redirect:
                    location = response.headers.get('location')
                    if not location:
                        raise ValueError('网页跳转地址为空。')
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                declared = response.headers.get('content-length', '')
                if declared.isdigit() and int(declared) > maximum:
                    raise DownloadTooLarge('附件超过大小限制。')
                chunks = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    chunks.extend(chunk)
                    if len(chunks) > maximum:
                        raise DownloadTooLarge('附件超过大小限制。')
                return Resource(url, response.headers.get('content-type', '').split(';', 1)[0].lower(), bytes(chunks))
    raise ValueError('网页跳转次数过多。')


def normalize_image(raw: bytes) -> bytes:
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError('单张图片不能超过5MB。')
    try:
        with Image.open(io.BytesIO(raw)) as original:
            if original.width * original.height > 25_000_000 or min(original.size) < 1:
                raise ValueError('图片尺寸过大。')
            image = ImageOps.exif_transpose(original).convert('RGBA')
            image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            canvas = Image.new('RGB', image.size, 'white')
            canvas.paste(image, mask=image.getchannel('A'))
            with io.BytesIO() as output:
                canvas.save(output, format='JPEG', quality=90)
                result = output.getvalue()
            image.close()
            canvas.close()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError('图片格式无法读取。') from exc
    if len(result) > MAX_IMAGE_BYTES:
        raise ValueError('图片处理后仍超过5MB。')
    return result


async def input_images(values: tuple[str, ...]) -> tuple[str, ...]:
    if len(values) > MAX_IMAGES:
        raise ValueError('一次最多附带5张图片。')
    images, seen = [], set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        if value.startswith('base64://') or value.startswith('data:image/'):
            if len(value) > MAX_IMAGE_BYTES * 4 // 3 + 200:
                raise ValueError('单张图片不能超过5MB。')
            encoded = value[9:] if value.startswith('base64://') else value.partition(',')[2]
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError('图片数据无效。') from exc
        else:
            raw = (await fetch_public(value)).data
        normalized = await asyncio.to_thread(normalize_image, raw)
        images.append('data:image/jpeg;base64,' + base64.b64encode(normalized).decode('ascii'))
    return tuple(images)
