"""Daily, out-of-band updates for the bot's own Codex executable."""
from __future__ import annotations

import asyncio
import base64
from contextlib import suppress
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import time

import httpx
from nonebot.log import logger

from bot.services import ai_router
from bot.services.ai_proxy import ensure_proxy, private_lock
from bot.services.paths import PROJECT_ROOT

REGISTRY = 'https://registry.npmjs.org/@openai/codex'
PRIVATE_DIR = PROJECT_ROOT / '.private'
DAY = 24 * 60 * 60
_task: asyncio.Task | None = None


def _target() -> Path:
    return PRIVATE_DIR / 'bin' / ('codex.exe' if os.name == 'nt' else 'codex')


def _host(target: Path) -> Path:
    return target.with_name('codex-code-mode-host' + target.suffix)


def _check_host(host: Path) -> None:
    subprocess.run([str(host), '--help'], check=True, timeout=10, env=ai_router.codex_environment(),
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _number(version: str) -> tuple[int, ...]:
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Expected a stable Codex version')
    return tuple(int(part) for part in version.split('.'))


def _installed(executable: Path) -> str:
    output = subprocess.check_output(
        [str(executable), '--version'], env=ai_router.codex_environment(),
        stderr=subprocess.DEVNULL, text=True, timeout=10,
    )
    return output.strip().removeprefix('codex-cli ')


def _client() -> httpx.Client:
    proxy = os.getenv('GPT_HTTP_PROXY', '').strip() or None
    return httpx.Client(timeout=60, proxy=proxy, trust_env=False)


def _metadata(client: httpx.Client, key: str) -> dict:
    return client.get(f'{REGISTRY}/{key}').raise_for_status().json()


def _install(client: httpx.Client, version: str) -> None:
    """Only replace the executable after verifying the official archive and binary."""
    _number(version)
    target = _target()
    system = {'Linux': 'linux', 'Windows': 'win32', 'Darwin': 'darwin'}.get(platform.system())
    machine = platform.machine().lower()
    arch = {'arm64': 'arm64', 'aarch64': 'arm64', 'amd64': 'x64', 'x86_64': 'x64'}.get(machine)
    if not system or not arch:
        raise RuntimeError('Unsupported Codex platform')
    release = f'{version}-{system}-{arch}'
    dist = _metadata(client, release)['dist']
    url = f'{REGISTRY}/-/codex-{release}.tgz'
    if dist['tarball'] != url:
        raise RuntimeError('Unexpected Codex archive URL')

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.codex-') as tmp:
        package = Path(tmp) / 'package.tgz'
        digest = hashlib.sha512()
        with client.stream('GET', url) as response, package.open('wb') as output:
            response.raise_for_status()
            for block in response.iter_bytes(256 * 1024):
                digest.update(block)
                output.write(block)
        if dist['integrity'] != 'sha512-' + base64.b64encode(digest.digest()).decode():
            raise RuntimeError('Codex package checksum mismatch')
        staged = Path(tmp) / target.name
        helper = _host(staged)
        # Astra uses this companion for native search even with shell access disabled.
        with tarfile.open(package, 'r:gz') as archive:
            for item in archive:
                if not item.isfile():
                    continue
                for path in (staged, helper):
                    if not item.name.endswith('/bin/' + path.name):
                        continue
                    with archive.extractfile(item) as source, path.open('xb') as output:
                        shutil.copyfileobj(source, output, length=256 * 1024)
                    path.chmod(0o755)
        if not staged.is_file() or (_number(version) >= (0, 180, 0) and not helper.is_file()):
            raise RuntimeError('Incomplete Codex archive')
        if _installed(staged) != version:
            raise RuntimeError('Codex version check failed')
        if helper.exists():
            _check_host(helper)
            _replace_pair(staged, target)
        else:
            os.replace(staged, target)


def _replace_pair(staged: Path, target: Path) -> None:
    """Keep the original host if the CLI cannot be replaced, e.g. on Windows."""
    host = _host(target)
    backup = staged.parent / 'previous-host'
    if host.exists():
        os.link(host, backup)
    os.replace(_host(staged), host)
    try:
        os.replace(staged, target)
    except BaseException:
        if backup.exists():
            os.replace(backup, host)
        else:
            host.unlink(missing_ok=True)
        raise


def install_codex(version: str) -> None:
    """Explicit installation from ai_setup, including version pinning."""
    PRIVATE_DIR.mkdir(exist_ok=True, mode=0o700)
    with private_lock(PRIVATE_DIR / 'codex-update.lock'), _client() as client:
        if version == 'latest':
            version = _metadata(client, 'latest')['version']
        print(f'Downloading and verifying Codex {version}...', flush=True)
        _install(client, version)
        print(f'Codex {version} installed with verified SHA-512 at {_target()}', flush=True)


def _enabled() -> bool:
    return ai_router.gpt_enabled() and os.getenv('GPT_CODEX_AUTO_UPDATE', 'true').strip().lower() in {'true','yes','on','1'}


def check_once() -> float:
    """Return seconds until the next check, including across service restarts."""
    target = _target()
    if (not _enabled() or not target.is_file() or target.is_symlink() or target.parent.is_symlink()
            or Path(ai_router.codex_command()).absolute() != target):
        return DAY
    with private_lock(PRIVATE_DIR / 'codex-update.lock'):
        marker = PRIVATE_DIR / 'codex-update.checked'
        if marker.exists():
            age = time.time() - marker.stat().st_mtime
            if 0 <= age < DAY:
                return DAY - age
        marker.touch(mode=0o600)
        current = _installed(target)
        ensure_proxy()
        with _client() as client:
            latest = _metadata(client, 'latest')['version']
            repair = latest == current and _number(current) >= (0, 180, 0) and not _host(target).is_file()
            if _number(latest) > _number(current) or repair:
                logger.info('Updating project Codex from {} to {}', current, latest)
                _install(client, latest)
                logger.info('Project Codex {} ready for new requests', latest)
    return DAY


async def _run() -> None:
    while True:
        try:
            delay = await asyncio.to_thread(check_once)
        except Exception as exc:
            logger.warning('Codex update failed ({}), keeping current version', type(exc).__name__)
            delay = DAY
        await asyncio.sleep(delay)


def start() -> asyncio.Task | None:
    global _task
    if _enabled() and (_task is None or _task.done()):
        _task = asyncio.create_task(_run(), name='codex-daily-update')
    return _task


async def stop() -> None:
    global _task
    task, _task = _task, None
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
