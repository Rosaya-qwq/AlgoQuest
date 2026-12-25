# AlgoQuest 的 GPT 订阅登录与换号

GPT 默认使用 `gpt-6.3-astra`、`xhigh`，具体沿用当前 `.env` 配置。比赛和日常默认优先用 GPT，保留 10% 订阅额度。GPT 不可用时由 DeepSeek 回答。

只有 `/ask` 首轮允许使用 Codex 原生联网。项目使用 `web_search="live"`，等效于 `codex --search`。默认配置下不传参数也能查网页索引。排查时看日志里的 `native_web_calls`，它表示本轮已完成的搜索工具事件数。普通回答可以为 0。需要核实资料却没查成时，GPT 会把查证任务交给 DeepSeek，再关闭联网整理一次。判题和翻译也保持关闭联网。

## 先选择登录在哪台机器

Bot运行在服务器，就必须在服务器登录；只在本机登录不会让服务器自动获得账号。本机与服务器各自保存登录信息；代理可在单独授权后私下部署，账号不会自动同步。

### 本机：从 Windows PowerShell 进入项目的 Ubuntu WSL

```powershell
wsl -d Ubuntu --cd /home/rosaya/AlgoQuest
```

看到Linux终端提示符后，再执行下文的 `.venv/bin/python ...` 命令。本项目原有Codex已安装，Bot旧的ChatGPT登录信息也还在，可先执行 `status`。

### 服务器：先登录服务器，再进入项目

```bash
ssh ubuntu@vlab.ustc.edu.cn
cd /home/ubuntu/AlgoQuest
```

Vlab如果额外要求平台账号，请在终端按其提示登录；不要把密码写进这些命令、Git或公开日志。服务器Codex与本地账号独立。

## 1. 查看状态，必要时安装Codex

```bash
.venv/bin/python -m scripts.ai_setup status
```

`Logged in using ChatGPT` 表示该机器的Bot目录已有订阅登录。若提示未安装Codex，执行：

```bash
.venv/bin/python -m scripts.ai_setup install-codex
```

默认安装官方 npm 最新稳定版。指定版本可用 `install-codex --codex-version 0.180.0`。安装器校验 SHA-512，检查主程序和配套的 `codex-code-mode-host`，通过后才替换。

当 `GPT_ENABLED=true` 且使用项目自带 Codex 时，Bot 默认每 24 小时在后台检查一次新版本。检查时间保存在 `.private/codex-update.checked`，重启后继续计时。更新失败保留旧版，下一周期再试。若要固定版本，把 `GPT_CODEX_AUTO_UPDATE` 设为 `false`。独立安装在别处的 Codex 不会被自动修改。

## 2. 登录ChatGPT订阅

```bash
.venv/bin/python -m scripts.ai_setup login
```

终端会给出一个登录链接和一次性设备码。操作顺序：

1. 保持这个终端开着，在自己电脑的浏览器打开它给出的链接。
2. 登录准备给Bot使用的ChatGPT账号，并输入终端的一次性设备码。
3. 按网页提示确认授权，回到终端等待成功。链接和设备码有时效，过期后重新运行命令。
4. 运行下面的 `status`、`quota` 确认。不要把设备码或 `.private/codex/auth.json` 发到群里。

```bash
.venv/bin/python -m scripts.ai_setup status
.venv/bin/python -m scripts.ai_setup quota
```

设备码登录可能需要先在ChatGPT的安全设置中启用；工作区账号可能需要管理员允许。如果设备码方式不可用，本机可以用：

```bash
.venv/bin/python -m scripts.ai_setup login --browser
```

浏览器方式会使用本机回调；在远程服务器优先使用设备码。远程必须使用浏览器回调时，可在自己的电脑先用 `ssh -L 1455:127.0.0.1:1455 ubuntu@vlab.ustc.edu.cn` 建立隧道，再在该SSH终端进入项目执行 `login --browser`，保持隧道至登录完成。

## 3. 看额度与试用

```bash
.venv/bin/python -m scripts.ai_setup quota
.venv/bin/python -m scripts.ai_setup test
```

`quota` 只读取额度，不生成回答。`remaining_percent` 取订阅5小时/周窗口中剩余较少的一个，`gpt_permitted: true` 表示达到当前保留门槛。

`test` 才会发一次很短的GPT请求，正常输出 `GPT订阅试用返回：OK`，会消耗少量订阅额度。额度不足或未知时，它会停止试用，不会偷偷用DeepSeek伪装成GPT成功。

`test --profile contest`检查比赛GPT判题模型；默认比赛与日常一样，使用6.3 Astra xhigh。

## 4. 登出Bot账号

```bash
.venv/bin/python -m scripts.ai_setup logout
```

这只清除当前机器 `.private/codex` 中的Bot登录，不会退出你平常Codex CLI或浏览器中的ChatGPT账号。Bot开启GPT路由但未登录时，正常请求会回退DeepSeek。

## 5. 切换到另一账号

当前有旧账号时，执行：

```bash
.venv/bin/python -m scripts.ai_setup switch-account
```

它会先登出Bot的旧账号，再开始新登录。浏览器中选择目标账号；如果网页总是自动使用旧号，就用无痕窗口打开终端链接，登录另一个账号。若已经手动登出，直接运行 `login` 即可。

换好后验证：

```bash
.venv/bin/python -m scripts.ai_setup status
.venv/bin/python -m scripts.ai_setup quota
.venv/bin/python -m scripts.ai_setup test
```

新请求会读取新登录信息，无需等待冷却。已在处理中的请求可能仍用旧账号完成。

## 6. 配置与重启

所有选项都在该机器项目根目录的 `.env`：

```env
GPT_ENABLED=true
GPT_MODEL=gpt-6.3-astra
GPT_REASONING_EFFORT=xhigh
GPT_JUDGE_REASONING_EFFORT=xhigh
GPT_SOLUTION_REASONING_EFFORT=xhigh
GPT_CONTEST_MODEL=gpt-6.3-astra
GPT_CONTEST_REASONING_EFFORT=xhigh
CONTEST_FLASH_FIRST_ENABLED=false
CONTEST_FLASH_MIN_SCORE=0.4
CONTEST_FLASH_MIN_CONFIDENCE=0.4
CONTEST_FLASH_TIMEOUT_SECONDS=30
GPT_MIN_REMAINING_PERCENT=10
GPT_QUOTA_TIMEOUT_SECONDS=15
GPT_TIMEOUT_SECONDS=600
GPT_CODEX_AUTO_UPDATE=true
GPT_CODEX_HOME=.private/codex
GPT_HTTP_PROXY=
```

只登录/换号不用重启；修改 `.env` 后，服务器执行 `sudo systemctl restart algoquest`，然后查看 `sudo journalctl -u algoquest -f`。本机手动运行的Bot则重启对应进程。

## 7. 连接超时怎么办

本次服务器已部署项目代理，并开启 `AI_PROXY_AUTOSTART`。直接运行 `ai_setup login/quota/test` 等联网命令时会自动启动或复用，不需要另开代理终端；Bot后续调用GPT前也会自动恢复。`logout` 与 `status` 不依赖代理。

`status` 成功只说明本地有登录信息，不代表当前网络能访问OpenAI。`quota`/`test` 超时应检查该机器的网络和 `.env` 的 `GPT_HTTP_PROXY`。

本机已配置的代理只在本机有效；地址保存在不入Git的 `.env` 中。服务器已使用自己的本机代理，不是直接访问你电脑的127.0.0.1；如手动换代理，需要改服务器自己的配置。不要把代理节点或登录文件上传Git；本项目普通同步也不会传 `.private/`。

### GPT 能回答但一直没有搜索事件

先检查 `.private/bin/` 里是否有同一发行包的 `codex` 和 `codex-code-mode-host`（Windows 带 `.exe`）。缺少后者时，普通问答仍可能成功，Astra 的原生搜索却无法启动。重新执行 `.venv/bin/python -m scripts.ai_setup install-codex` 能一起安装两者。启用自动更新时，检查到当前稳定版缺少辅助程序也会补装。

### 用 systemd 保持项目代理在线

需要独立托管代理时，可以把 `.venv/bin/python -m scripts.ai_setup proxy-serve` 作为前台服务，以 Bot 账号从项目根目录运行，设置 `Restart=on-failure` 并让它先于 Bot 启动。此命令只监听本机，端口已被占用时会退出。节点文件仍放在原来的私有目录，无需把账号或代理配置写进服务文件。已有常驻代理时，Bot 和安装工具会复用它。

## 官方参考

- [Codex 联网模式与命令行参数](https://developers.openai.com/codex/config-basic#web-search-mode)
- [App Server 搜索事件](https://developers.openai.com/codex/app-server)

- 登录、设备码与凭据存储：https://learn.chatgpt.com/docs/auth
- 官方app-server的账号与额度接口：https://learn.chatgpt.com/docs/app-server

GPT请求默认最多600秒；取消60秒跨请求冷却。当前失败只回退当前请求，后续请求重新尝试。排查时先看日志中的stage与elapsed，区分账号/额度查询和模型作答超时，不需要因一次生成超时立即登出。
