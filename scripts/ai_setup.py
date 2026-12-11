"""Bot-only ChatGPT subscription login; credentials stay in ignored .private/."""
from __future__ import annotations
import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import tarfile

import httpx
from bot.services.ai_router import (CodexFailure,CodexRPC,codex_command,codex_environment,codex_home,subscription_quota)
from bot.services.ai_router import model_for_task,effort_for_task
from bot.services.paths import PROJECT_ROOT
from bot.services.ai_proxy import ensure_proxy,ProxyFailure
PRIVATE_DIR=PROJECT_ROOT/'.private'


def _get(url):
    proxy=os.getenv('GPT_HTTP_PROXY','').strip() or None
    with httpx.Client(timeout=60,follow_redirects=True,proxy=proxy) as client:
        response=client.get(url)
        response.raise_for_status()
        return response


def install_codex(version: str):
    print("[1/3] Reading official Codex package metadata...", flush=True)
    if version == "latest":
        version = str(_get("https://registry.npmjs.org/@openai/codex/latest").json()["version"])
    system = {"Linux": "linux", "Windows": "win32", "Darwin": "darwin"}.get(platform.system())
    machine = platform.machine().lower()
    architecture = "arm64" if machine in {"arm64", "aarch64"} else "x64" if machine in {"amd64", "x86_64"} else None
    if not system or not architecture:
        raise RuntimeError("Unsupported Codex platform; install @openai/codex manually.")
    metadata = _get(f"https://registry.npmjs.org/@openai/codex/{version}-{system}-{architecture}").json()
    distribution = metadata["dist"]
    print("[2/3] Downloading the native package...", flush=True)
    content = _get(distribution["tarball"]).content
    algorithm, expected = distribution["integrity"].split("-", 1)
    if algorithm != "sha512" or base64.b64encode(hashlib.sha512(content).digest()).decode() != expected:
        raise RuntimeError("Codex package checksum mismatch.")
    print("[3/3] SHA-512 verified; installing the executable...", flush=True)
    name = "codex.exe" if system == "win32" else "codex"
    target = PRIVATE_DIR / "bin" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as archive:
        matches = [item for item in archive.getmembers() if item.isfile() and item.name.endswith("/bin/" + name)]
        if len(matches) != 1:
            raise RuntimeError("Unexpected Codex archive layout.")
        target.write_bytes(archive.extractfile(matches[0]).read())
    target.chmod(0o755)
    print(f"Codex {version} installed with verified SHA-512. Set GPT_CODEX_COMMAND={target}")



def auth_command(action: str, *, browser: bool=False) -> int:
    codex_home().mkdir(parents=True,exist_ok=True,mode=0o700)
    argv=[codex_command()]
    if action=='logout': argv+=['logout']
    elif action=='status': argv+=['login','status']
    else: argv+=['login']+([] if browser else ['--device-auth'])
    argv+=['-c','cli_auth_credentials_store="file"','-c','forced_login_method="chatgpt"']
    print('Bot独立登录目录：'+str(codex_home().resolve()),flush=True)
    return subprocess.call(argv,env=codex_environment())


async def quota_status():
    quota=await subscription_quota()
    print(json.dumps({'remaining_percent':quota.remaining_percent,'gpt_permitted':quota.permitted,
        'reason':quota.reason,'windows_remaining':dict(quota.windows)},ensure_ascii=False,indent=2))


async def trial(profile='practice'):
    print('仅发送一次短请求进行试用，会使用少量订阅额度。',flush=True)
    async with asyncio.timeout(float(os.getenv('GPT_TIMEOUT_SECONDS','180'))):
        async with CodexRPC() as rpc:
            quota=await rpc.quota()
            if not quota.permitted:
                print('暂不试用：'+quota.reason+'；请先登录或检查订阅剩余额度。')
                return 2
            result=await rpc.complete(system='只进行一次连通性测试，只回复OK，不使用工具。',prompt='只回复OK。',
                json_output=False,model=model_for_task('judge',profile),effort=effort_for_task('judge',profile))
            print('GPT订阅试用返回：'+result[:200])
    return 0


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['install-codex','login','logout','switch-account','status','quota','test'])
    parser.add_argument('--browser',action='store_true',help='Use browser callback login instead of device auth')
    parser.add_argument('--codex-version',default='latest')
    parser.add_argument('--profile',choices=['practice','contest'],default='practice',help='Select practice or contest GPT profile for the test action')
    args=parser.parse_args(argv)
    if args.action in {'install-codex','login','switch-account','quota','test'}:
        state=ensure_proxy()
        if state!='disabled':print('本地代理：'+('已自动启动' if state=='started' else '已在运行，直接复用'),flush=True)
    if args.action=='install-codex':
        install_codex(args.codex_version)
        return 0
    if args.action in {'login','logout','status'}:
        return auth_command(args.action,browser=args.browser)
    if args.action=='switch-account':
        code=auth_command('logout')
        return code if code else auth_command('login',browser=args.browser)
    if args.action=='test': return asyncio.run(trial(args.profile))
    asyncio.run(quota_status())
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except CodexFailure as exc:
        print(f'GPT订阅暂不可用（{exc}）。先运行 login；登录后可用 quota 查看额度。')
        raise SystemExit(1)
    except ProxyFailure as exc:
        print(f'项目代理启动失败（{exc}）。检查AI_PROXY_COMMAND、AI_PROXY_NODE_FILE和GPT_HTTP_PROXY。')
        raise SystemExit(1)
    except (OSError,ValueError,RuntimeError,httpx.HTTPError,asyncio.TimeoutError) as exc:
        print(f'操作未完成（{type(exc).__name__}）。检查Codex安装、GPT_HTTP_PROXY及登录状态。')
        raise SystemExit(1)
