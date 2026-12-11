"""Bounded QQ avatar downloads, kept only in memory for the current rendering."""
from __future__ import annotations

import asyncio
import base64
import io
import re

import httpx
from PIL import Image, ImageOps

MAX_AVATAR_BYTES = 1024 * 1024
AVATAR_BATCH_SECONDS = 8.0


async def download_avatars(user_ids: list[str], *, size: int = 72) -> dict[str, Image.Image]:
    avatars: dict[str, Image.Image] = {}
    ids = list(dict.fromkeys(str(uid) for uid in user_ids if re.fullmatch(r'[0-9]{5,12}', str(uid))))
    if not ids:
        return avatars
    semaphore = asyncio.Semaphore(6)
    async with httpx.AsyncClient(timeout=5.0, follow_redirects=True, trust_env=False) as client:
        async def fetch(uid):
            async with semaphore:
                try:
                    pixels = 640 if size > 100 else 100
                    async with client.stream('GET', f'https://q1.qlogo.cn/g?b=qq&nk={uid}&s={pixels}') as response:
                        response.raise_for_status()
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            content.extend(chunk)
                            if len(content) > MAX_AVATAR_BYTES:
                                return
                    with Image.open(io.BytesIO(content)) as image:
                        if image.width > 2048 or image.height > 2048:
                            return
                        avatars[uid] = ImageOps.fit(image.convert('RGBA'), (size, size), method=Image.Resampling.LANCZOS)
                except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
                    # The table always has a fallback; a missing avatar is harmless.
                    return
        tasks = [asyncio.create_task(fetch(uid)) for uid in ids]
        try:
            async with asyncio.timeout(AVATAR_BATCH_SECONDS):
                await asyncio.gather(*tasks)
        except TimeoutError:
            pass
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    return avatars


async def avatar_data_uris(user_ids: list[str], *, size: int = 52) -> dict[str, str]:
    images = await download_avatars(user_ids, size=size)
    result = {}
    for uid, image in images.items():
        with io.BytesIO() as output:
            image.save(output, format='PNG')
            result[uid] = 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
        image.close()
    return result
