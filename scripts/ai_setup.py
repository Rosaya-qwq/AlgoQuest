"""Local-only Codex subscription login and private single-node proxy setup.

Run with: python -m scripts.ai_setup --help
Secrets stay in the Git-ignored project .private/ directory. This helper has no server upload or Git operation.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import time
import tarfile
import zipfile
from urllib.parse import urlsplit

import httpx

from bot.services.ai_router import (CodexFailure, codex_command, codex_environment, codex_home,
                                    executable_path, local_path, subscription_quota)
from bot.services.paths import PROJECT_ROOT

PRIVATE_DIR = PROJECT_ROOT / ".private"


def _private_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
    if os.name != "nt":
        path.chmod(0o600)


def _get(url: str) -> httpx.Response:
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        result = client.get(url)
        result.raise_for_status()
        return result


def install_codex(version: str):
    print("[1/3] Reading official Codex package metadata...", flush=True)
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


def install_proxy():
    print("[1/3] Reading official Mihomo release metadata...", flush=True)
    system = platform.system()
    architecture = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "amd64-compatible"
    prefix = f"mihomo-{'windows' if system == 'Windows' else 'linux'}-{architecture}-"
    if system not in {"Linux", "Windows"}:
        raise RuntimeError("Install a local Mihomo core manually on this platform.")
    release = _get("https://api.github.com/repos/MetaCubeX/mihomo/releases/latest").json()
    assets = [item for item in release["assets"] if item["name"].startswith(prefix)
              and item["name"].endswith(".zip" if system == "Windows" else ".gz")]
    if len(assets) != 1:
        raise RuntimeError("Cannot select one compatible Mihomo release.")
    asset = assets[0]
    print("[2/3] Downloading the compatible proxy core...", flush=True)
    content = _get(asset["browser_download_url"]).content
    expected = asset.get("digest", "")
    if not expected.startswith("sha256:") or hashlib.sha256(content).hexdigest() != expected.split(":", 1)[1]:
        raise RuntimeError("Mihomo release SHA-256 verification failed.")
    print("[3/3] SHA-256 verified; installing the executable...", flush=True)
    target = PRIVATE_DIR / "bin" / ("mihomo.exe" if system == "Windows" else "mihomo")
    target.parent.mkdir(parents=True, exist_ok=True)
    if system == "Windows":
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = [name for name in archive.namelist() if name.endswith(".exe")]
            if len(names) != 1:
                raise RuntimeError("Unexpected Mihomo archive layout.")
            target.write_bytes(archive.read(names[0]))
    else:
        target.write_bytes(gzip.decompress(content))
    target.chmod(0o755)
    print(f"Mihomo {release['tag_name']} installed with verified SHA-256. Set AI_PROXY_COMMAND={target}")


def proxy_command() -> tuple[list[str], Path]:
    command = os.getenv("AI_PROXY_COMMAND", "").strip()
    if not command:
        command = str(PRIVATE_DIR / "bin" / ("mihomo.exe" if os.name == "nt" else "mihomo"))
    command = executable_path(command)
    path = local_path(os.getenv("AI_PROXY_NODE_FILE", ".private/proxy/node.json").strip() or ".private/proxy/node.json")
    if not path.is_file():
        raise RuntimeError("Private node file is missing; configure AI_PROXY_NODE_FILE locally.")
    node = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(node, dict) or not node.get("type") or not node.get("server"):
        raise RuntimeError("The private node file must contain one Mihomo proxy object.")
    if any(key in node for key in ("proxies", "proxy-providers", "proxy-groups")):
        raise RuntimeError("Supply one node, not an entire subscription.")
    endpoint = urlsplit(os.getenv("GPT_HTTP_PROXY", "http://127.0.0.1:17898"))
    if endpoint.scheme != "http" or endpoint.hostname not in {"127.0.0.1", "localhost"} or not endpoint.port:
        raise RuntimeError("The managed proxy must use an http://127.0.0.1:PORT listener.")
    directory = PRIVATE_DIR / "proxy"
    config = directory / "runtime.json"
    _private_json(config, {
        "mixed-port": endpoint.port, "bind-address": "127.0.0.1", "allow-lan": False,
        "ipv6": False, "mode": "rule", "log-level": "warning",
        "proxies": [dict(node, name="AQ-PRIVATE-NODE")],
        "proxy-groups": [{"name": "AQ-OUT", "type": "select", "proxies": ["AQ-PRIVATE-NODE"]}],
        "rules": ["MATCH,AQ-OUT"], "tun": {"enable": False},
    })
    return [command, "-d", str(directory), "-f", str(config)], directory


def start_proxy():
    command, directory = proxy_command()
    # Never stop or replace a process merely because it owns the requested port.
    endpoint = os.getenv("GPT_HTTP_PROXY", "http://127.0.0.1:17898")
    try:
        with httpx.Client(proxy=endpoint, timeout=5) as client:
            if client.get("https://chatgpt.com/cdn-cgi/trace").status_code == 200:
                print("The configured proxy is already reachable; no process was changed.")
                return
    except httpx.HTTPError:
        pass
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    with (directory / "core.log").open("ab") as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **options)
    _private_json(directory / "process.json", {"pid": process.pid, "command": command})
    time.sleep(0.25)
    if process.poll() is not None:
        raise RuntimeError("The local proxy exited; check its private core.log.")
    print(f"Private proxy launched (PID {process.pid}); run proxy-check to verify the exit country.")


def stop_proxy():
    state = PRIVATE_DIR / "proxy/process.json"
    if not state.is_file():
        print("No managed proxy process record.")
        return
    data = json.loads(state.read_text())
    pid = int(data["pid"])
    # Check exact process command to avoid killing an unrelated recycled PID.
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x1000 | 0x0001, False, pid)
        if not handle:
            raise RuntimeError("Cannot verify the proxy PID; refusing to stop it.")
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buffer))
            kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
            kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                raise RuntimeError("Cannot verify the proxy executable.")
            if Path(buffer.value).resolve() != Path(data["command"][0]).resolve():
                raise RuntimeError("Recorded PID belongs to another executable; refusing to stop it.")
            if not kernel.TerminateProcess(handle, 0):
                raise RuntimeError("Could not stop the verified proxy process.")
        finally:
            kernel.CloseHandle(handle)
        state.unlink()
        print("Managed proxy stopped.")
        return
    proc = Path(f"/proc/{pid}/cmdline")
    if proc.is_file():
        argv = proc.read_bytes().rstrip(b"\0").decode().split("\0")
        if argv != data["command"]:
            raise RuntimeError("Recorded PID belongs to another process; refusing to stop it.")
        os.kill(pid, signal.SIGTERM)
    state.unlink()
    print("Managed proxy stopped.")


def proxy_check():
    endpoint = os.getenv("GPT_HTTP_PROXY", "").strip()
    if not endpoint:
        raise RuntimeError("GPT_HTTP_PROXY is empty.")
    with httpx.Client(proxy=endpoint, timeout=30) as client:
        result = client.get("https://chatgpt.com/cdn-cgi/trace")
        result.raise_for_status()
        trace = dict(line.split("=", 1) for line in result.text.splitlines() if "=" in line)
    print(f"ChatGPT HTTPS reached through the configured proxy. Exit country: {trace.get('loc', 'unknown')}")


async def status():
    quota = await subscription_quota()
    print(json.dumps({"remaining_percent": quota.remaining_percent,
                      "gpt_permitted": quota.permitted, "reason": quota.reason,
                      "windows_remaining": dict(quota.windows)}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install-codex", "install-proxy", "login", "quota", "proxy-start", "proxy-run", "proxy-stop", "proxy-check"])
    parser.add_argument("--codex-version", default="0.174.0")
    args = parser.parse_args()
    if args.action == "install-codex":
        install_codex(args.codex_version)
    elif args.action == "install-proxy":
        install_proxy()
    elif args.action == "login":
        codex_home().mkdir(parents=True, exist_ok=True, mode=0o700)
        raise SystemExit(subprocess.call([codex_command(), "login", "--device-auth", "-c", 'cli_auth_credentials_store="file"'], env=codex_environment()))
    elif args.action == "quota":
        asyncio.run(status())
    elif args.action == "proxy-start":
        start_proxy()
    elif args.action == "proxy-stop":
        stop_proxy()
    elif args.action == "proxy-check":
        proxy_check()
    else:
        command, _ = proxy_command()
        raise SystemExit(subprocess.call(command))


if __name__ == "__main__":
    try:
        main()
    except CodexFailure as exc:
        print(f"Codex subscription unavailable ({exc}); run the login command or check proxy settings.")
        raise SystemExit(1)
    except (OSError, ValueError, RuntimeError, httpx.HTTPError, asyncio.TimeoutError) as exc:
        # Network exception URLs could contain proxy passwords; print only type.
        print(f"AI setup failed ({type(exc).__name__}). Check local configuration and login.")
        raise SystemExit(1)
