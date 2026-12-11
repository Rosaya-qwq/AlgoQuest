"""Bound generated image caches without touching source assets or text records."""
from __future__ import annotations
import asyncio
from contextlib import suppress
import os
import json
from pathlib import Path
import time
from urllib.parse import unquote,urlparse
from bot.services.paths import runtime_data_dir
from nonebot.log import logger

_task=None


def _number(name,default,minimum):
    try: return max(minimum,int(os.getenv(name,str(default))))
    except ValueError: return default


def roots() -> list[tuple[Path,int]]:
    data=runtime_data_dir()
    ttl=_number('ALGOQUEST_IMAGE_CACHE_TTL_SECONDS',300,30)
    return [(data/path,ttl) for path in (
        'codeforces/rendered','atcoder/rendered','solutions','submissions/ranklist',
        'contests/boards','contests/assets')]+[(data/'tutorials/images',86400)]


def touch(path: Path):
    path=Path(path)
    try:
        if not path.is_symlink() and any(path.resolve().is_relative_to(root.resolve()) for root,_ in roots()):
            if path.is_file(): os.utime(path,None)
    except OSError:
        pass


def touch_message(message):
    from nonebot.adapters.onebot.v11 import Message
    try:
        for segment in Message(message):
            if segment.type!='image': continue
            value=str(segment.data.get('file',''))
            parsed=urlparse(value)
            if parsed.scheme=='file':
                path=unquote(parsed.path)
                if os.name=='nt' and len(path)>2 and path[0]=='/' and path[2]==':': path=path[1:]
                touch(Path(path))
            elif not parsed.scheme and value:
                touch(Path(value))
    except (TypeError,ValueError):
        pass


def protected_images() -> set[Path]:
    """The active and buffered problem images outlive temporary result cards."""
    data=runtime_data_dir()
    protected=set()
    for source in ('codeforces','atcoder'):
        root=data/source
        for state_path in (root/'states').glob('*.json'):
            try:
                state=json.loads(state_path.read_text(encoding='utf-8'))
                for slot in ('cur_state','next_state'):
                    raw=state.get(slot)
                    if not isinstance(raw,dict): continue
                    image_root=data/({'cf':'codeforces','at':'atcoder'}.get(raw.get('source'),source))/'rendered'
                    for field in ('statement_image','samples_image'):
                        if not raw.get(field): continue
                        path=Path(raw[field])
                        protected.add(path.resolve())
                        # Cached metadata may have come from another machine.
                        protected.add((image_root/path.parent.name/path.name).resolve())
            except (OSError,ValueError,TypeError,AttributeError):
                continue
    return protected


def cleanup(*,now: float|None=None) -> int:
    now=time.time() if now is None else now
    protected=protected_images()
    files=[]
    for root,ttl in roots():
        if not root.is_dir() or root.is_symlink(): continue
        for base,dirs,names in os.walk(root,followlinks=False):
            dirs[:]=[name for name in dirs if not (Path(base)/name).is_symlink()]
            for name in names:
                path=Path(base)/name
                if path.suffix.lower() not in {'.png','.jpg','.jpeg','.gif','.webp','.svg'} or path.is_symlink(): continue
                try:
                    stat=path.stat()
                    files.append((stat.st_mtime,path,stat.st_size,ttl))
                except FileNotFoundError: pass
    total=sum(item[2] for item in files)
    maximum=_number('ALGOQUEST_IMAGE_CACHE_MAX_MB',256,1)*1024*1024
    removed=0
    for modified,path,size,ttl in sorted(files):
        if path.resolve() in protected: continue
        # A recently generated/uploading image is never evicted for space.
        if now-modified<30 or (now-modified<ttl and total<=maximum): continue
        try:
            if path.stat().st_mtime!=modified: continue
            path.unlink()
            total-=size
            removed+=1
        except FileNotFoundError: pass
    return removed


async def _loop():
    while True:
        try:
            removed=await asyncio.to_thread(cleanup)
            if removed: logger.info(f'Cleared {removed} expired image cache files')
        except asyncio.CancelledError: raise
        except Exception as exc: logger.warning(f'Image cache cleanup failed ({type(exc).__name__})')
        await asyncio.sleep(60)


def start():
    global _task
    if _task is None or _task.done(): _task=asyncio.create_task(_loop())


async def stop():
    global _task
    if _task:
        _task.cancel()
        with suppress(asyncio.CancelledError): await _task
        _task=None
