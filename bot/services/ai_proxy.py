"""Start the project's private loopback-only proxy, without exposing its node."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

from bot.services.paths import PROJECT_ROOT


class ProxyFailure(RuntimeError):
    """Only bounded, non-secret reason codes are used as messages."""


def enabled() -> bool:
    return os.getenv('AI_PROXY_AUTOSTART','false').strip().lower() in {'1','true','yes','on'}


def _path(raw: str) -> Path:
    path=Path(os.path.expandvars(raw)).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT/path


def _endpoint() -> tuple[str,int]:
    try:
        value=urlsplit(os.getenv('GPT_HTTP_PROXY','').strip())
        if value.scheme!='http' or value.hostname not in {'localhost','127.0.0.1'} or not value.port or value.username or value.password:
            raise ValueError
        return '127.0.0.1',value.port
    except ValueError:
        raise ProxyFailure('managed_proxy_requires_loopback_http') from None


def _listening(host: str,port: int) -> bool:
    try:
        with socket.create_connection((host,port),timeout=.5):return True
    except OSError:return False


def _private_directory() -> Path:
    directory=PROJECT_ROOT/'.private/proxy'
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    if os.name!='nt':directory.chmod(0o700)
    return directory


def _write_private(path: Path,value):
    descriptor,temporary=tempfile.mkstemp(prefix=path.name+'.',dir=path.parent)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8') as file:
            json.dump(value,file,ensure_ascii=False)
        os.replace(temporary,path)
        if os.name!='nt':path.chmod(0o600)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextmanager
def private_lock(path: Path):
    descriptor=os.open(path,os.O_CREAT|os.O_RDWR,0o600)
    with os.fdopen(descriptor,'r+b') as file:
        if os.name=='nt':
            import msvcrt
            file.write(b'0');file.flush();file.seek(0)
            msvcrt.locking(file.fileno(),msvcrt.LK_LOCK,1)
            try:yield
            finally:
                file.seek(0);msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(file,fcntl.LOCK_EX)
            try:yield
            finally:fcntl.flock(file,fcntl.LOCK_UN)


def _command(port: int,directory: Path) -> list[str]:
    raw=os.getenv('AI_PROXY_COMMAND','').strip() or ('.private/bin/mihomo.exe' if os.name=='nt' else '.private/bin/mihomo')
    executable=str(_path(raw)) if '/' in raw or '\\' in raw else shutil.which(raw)
    if not executable or not Path(executable).is_file():raise ProxyFailure('proxy_executable_missing')
    node_path=_path(os.getenv('AI_PROXY_NODE_FILE','.private/proxy/node.json').strip())
    try:node=json.loads(node_path.read_text(encoding='utf-8'))
    except (OSError,ValueError):raise ProxyFailure('proxy_node_missing_or_invalid') from None
    if not isinstance(node,dict) or not node.get('type') or not node.get('server') or any(key in node for key in ('proxies','proxy-providers','proxy-groups')):
        raise ProxyFailure('proxy_node_missing_or_invalid')
    config=directory/'runtime.json'
    _write_private(config,{
        'mixed-port':port,'bind-address':'127.0.0.1','allow-lan':False,'ipv6':False,
        'mode':'rule','log-level':'warning','tun':{'enable':False},
        'proxies':[dict(node,name='AQ-PRIVATE-NODE')],
        'proxy-groups':[{'name':'AQ-OUT','type':'select','proxies':['AQ-PRIVATE-NODE']}],
        'rules':['MATCH,AQ-OUT'],
    })
    return [executable,'-d',str(directory),'-f',str(config)]


def serve_proxy() -> None:
    """Run the project proxy in the foreground for a service manager."""
    host, port = _endpoint()
    directory = _private_directory()
    with private_lock(directory / 'startup.lock'):
        if _listening(host, port):
            raise ProxyFailure('proxy_port_already_in_use')
        command = _command(port, directory)
        _write_private(directory / 'process.json', {'pid': os.getpid(), 'command': command})
        os.execv(command[0], command)


def ensure_proxy() -> str:
    """Return disabled/reused/started. Never stop or replace a port's owner."""
    if not enabled():return 'disabled'
    host,port=_endpoint()
    if _listening(host,port):return 'reused'
    directory=_private_directory()
    with private_lock(directory/'startup.lock'):
        if _listening(host,port):return 'reused'
        command=_command(port,directory)
        log_path=directory/'core.log'
        descriptor=os.open(log_path,os.O_CREAT|os.O_WRONLY|os.O_APPEND,0o600)
        if os.name!='nt':os.chmod(log_path,0o600)
        options={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {'start_new_session':True}
        with os.fdopen(descriptor,'ab') as log:
            process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=log,stderr=log,**options)
        _write_private(directory/'process.json',{'pid':process.pid,'command':command})
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            if process.poll() is not None:raise ProxyFailure('proxy_exited')
            if _listening(host,port):return 'started'
            time.sleep(.1)
        # This is our own newly launched child, never a PID read from a file.
        if process.poll() is None:
            process.terminate()
            try:process.wait(timeout=2)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        raise ProxyFailure('proxy_start_timeout')
