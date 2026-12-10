# AGENT.md — AlgoQuest 维护指南（给 AI/协作者）

这份文档记录项目结构、关键模块、以及判题/题解的调参方式，便于后续持续维护。面向人类读者的功能说明在 [README.md](README.md)；本文件侧重“代码在哪、怎么改、改了会影响什么”。

## 技术栈与运行

- 最低 Python 3.11、推荐/本地测试 Python 3.12 + NoneBot2 + OneBot v11 适配器，QQ 侧经 SnowLuma/NapCat 接入。
- 虚拟环境：`.venv/`。跑测试：`.venv/bin/python -m pytest -q`。
- 配置来自项目根目录 `.env`（不入 Git）；`.env.example` 是模板。自定义 `DEEPSEEK_*` 变量由 `bot/services/deepseek.py` 顶部 `load_dotenv(".env")` 显式加载，NoneBot 本身只读自己的配置键。
- 运行数据目录由 `bot/services/paths.py::runtime_data_dir()` 决定，默认项目根 `data/`，可用 `ALGOQUEST_DATA_DIR` 覆盖。

## 目录速查

- `bot/plugins/` — 命令入口（on_command），一个功能一个文件。只做参数解析、权限判断、调用 service、发消息。
- `bot/services/` — 业务逻辑与外部调用。无副作用的纯逻辑尽量放这里，方便测试。
- `tests/` — pytest，用 httpx MockTransport 打桩 DeepSeek，不打真实网络。

## 关键模块

### 渲染管线（题面与题解共用）

- `bot/services/html_render.py`
  - `build_html(*, title, blocks, subtitle=, meta_items=, footer_text=, ...)` 把结构化 blocks 组装成 MathJax-ready 的 HTML。
  - `render_html_to_png(html, output_path, *, width=960)` 用 Playwright 截图成 PNG，带 `_render_lock` 串行化。
- `bot/services/deepseek.py::_parse_markdown_blocks(md_text)` 把 markdown 文本切成 blocks（heading / paragraph / list_item / pre / note / ...）。这是把任意 DeepSeek markdown 回复变成图片的入口。
- 任何「要把一段 markdown 变成图片」的功能都应复用这三者，不要另写渲染。

### 参考题解与图片输出

- bot/services/tutorials.py：洛谷登录 Cookie 只从 .env 读取；按 ?orderBy=time 最后一页最后一篇选取，缓存正文与配图。失效时回退已有缓存/官方参考。
- bot/services/solutions.py：复用 Markdown → blocks → HTML → PNG 管线；保留引用配图位置，未引用的参考图放附录。配图缓存与最终 PNG 缓存独立，不记录 Cookie。
- bot/plugins/problem_random.py::send_solution_image()：放弃、提交通过及强制通过共用图片发送。

### /submit 判题

- 引用 `bot/services/submission_refs.py`：只记录实际接收的提交，以作者、会话和题目快照核验整条链；原文增量 + 父消息 ID 持久化到 references.sqlite3。换题即时清理，后台 60 秒清理，TTL 24 小时/总量 1000 条；最多 20 层、合并 48000 字符，不读取任意 QQ 聊天。测试 tests/test_submission_refs.py 覆盖引用隔离和清理，禁止对真实 QQ 发测试消息。
- 逻辑 `bot/services/submission.py`：
  - `record_submission_result` 只记录提交/解题数，不再有 RatingUpdate 或加分算法；`SubmissionUpdate` 用于返回计数。旧 users.json 的积分字段在规范化时递归删除，保存时也不会恢复。
  - `bot/services/practice_migration.py` 在首次启动迁移统计并清理旧榜单/题解 PNG，保留题面、题库和参考配图。不要靠清空全部 data 或提升题面 RENDER_VERSION 来迁移。题库内部 rating 用于选难度，不能删除。
  - 多段 submission 按时间合并，后文明确修正优先；公开反馈用简短口语，不泄露题解。系统提示默认倾向通过，仅要求关键构造和证明思路，不要求常规细节。
  - 机械门槛在 `_parse_review_payload()`：只有核心核验项被显式 `FAIL` 才拦截；`UNKNOWN`/空/缺失视为「未被推翻」；阈值 `score ≥ 0.5`、`confidence ≥ 0.5`；`checks` 整体缺失记 UNCERTAIN。
  - 要调宽严度：改 prompt 的倾向描述 + `_parse_review_payload` 的 `core_fail_keys` / 阈值。对应测试在 `tests/test_submission.py`。

### Contest / Duel Rating 核心

- 普通rank由ranklist.py聚合练习成功解题计数与当前bot的contest_accounts；按整数AQ Rating降序，再按IMP/H/M/E/CI计数向量降序，二者相同共享名次。未有账户的练习用户按AQ_INITIAL_RATING（默认1500）展示，不因看榜创建账户/报名。0AC参赛者/人工设分账户可上榜，排除Bot自身，不串其他Bot的AQ账户。个人卡片、前30昵称/头像来源与全榜同源，图片显示AQ；比赛ID榜继续ACM。练习users.json仍不存Rating。

- `bot/services/rating.py` 为纯计算，不依赖 NoneBot、环境、网络或存储。Perf 与比赛名次独立：`estimate_performance` 用所有题目难度和二元 AC 结果估计整数 Perf；`standing_from_results` 只累加 AC 题罚时，未通过的次数与罚时完全忽略。
- `calculate_rating_changes` 按通过数降序、AC 总罚时升序比较每一对，排名高者加、低者减，同名次不交换。Perf 只用连续 sigmoid 倍率调幅，默认 floor=.25；必须固定赛前 Rating、共用 K/(N-1)、成对转移，并统一整数配平以严格零和。
- `rate_contest` 包装两层，2 人直接复用为 Duel。后续持久化必须与练习 users.json 隔离，练习迁移会删除旧 rating 字段；不要顺手重新给 /submit 加分。
- 修改计算后跑 `tests/test_rating.py` 和 `python -m scripts.simulate_rating`。模拟输出在 data/simulations/rating/，覆盖 20 人场、2/20/200 人规模、连续 100 场、4 难题高 Perf 输给 5 简单题低 Perf，以及零和/整数/幅度上限。不接真实 QQ、不读写真实选手分数。

### 统一 AI 路由与本地凭据

- 最新授权：GPT 使用 ChatGPT/Codex 订阅额度，所有AI入口优先GPT，额度不足回退DeepSeek。用户允许用当前账号做少量验证，不能消耗大量额度；当前账号授权只放在项目 .private/codex 内的独立 GPT_CODEX_HOME，不能修改个人全局Codex登录。
- **最新授权：用户要求账号、节点、程序统一放项目 .private/，并让本地同步脚本支持显式 --push --private 上传必要文件。Git 始终忽略 .private/，普通同步仍不得传私密目录；只有明确使用 --private 才传 bin/、codex/auth.json、proxy/node.json，不传缓存/日志/PID。当前轮只改脚本与本地目录，没有实际连接/上传服务器。** .env 本地、.env.example 无凭据。相对路径以 PROJECT_ROOT 解析，不能按临时 Codex cwd 解析。
- bot/services/ai_router.py 通过官方 Codex app-server stdio 协议读取 account/rateLimits/read 和发起临时无工具对话；每次请求前检查指定quota桶primary/secondary最小剩余值，默认>=10%。未知/不足/禁用/异常回退DeepSeek；额外credits和重置券不能绕过阈值。
- 翻译/题解位于 deepseek.py，判题位于 submission.py，无分题估值在 contest_problems.py，均通过 route_completion；旧DeepSeek代码是fallback。新增AI请求也必须接同一路由，不能另写绕过阈值的GPT客户端。
- scripts/ai_setup.py 提供官方CLI/代理核下载校验、独立设备登录、额度查询、本机单节点代理启动/检查/停止。ai_setup 没有上传功能；本地 .sync_vlab/sync.py 的 --private 才允许显式同步私密文件，工具和平台凭据始终排除。默认 .env 仍按原要求上传，可加 --keep-env 保留服务器 Token。登录链接/一次性码应由用户在实际机器终端获取，不记录或提交。Windows使用原生codex.exe，Linux用原生codex，避免跨WSL误用登录。
- tests/conftest.py 默认关闭真实GPT，路由测试只能mock；运行真实Bot或向QQ发测试消息仍禁止。测试账号只进行少量合成题判题验证。修改路由后跑 tests/test_ai_router.py 和全套 pytest。

### AQ 与建赛（当前阶段）

- 用户最新决定：CF/AT 固定映射到 AQ，不使用比赛结果修正题目难度。`bot/services/aq_rating.py` 使用固定单调分段映射，比赛结果不修正题目难度。`source/aq_difficulty_seeds.json` 的 23 道是内容估计，不是测量统计，不声称高难题已完整求解。原站分数保存在 `source_rating`，同题源相同原站分数必须同AQ值；禁止逐题AI评估覆盖有分题的公式。默认拟合锚点在 source/aq_rating_mapping.json，可用 AQ_RATING_CF_ANCHORS / AQ_RATING_AT_ANCHORS 替换。仅无原站分数的题允许内容估值。
- 两站练习分组共用 `.env` 的 `AQ_RATING_*`，原 `CF_RATING_*` / `AT_RATING_*` 不再生效。题库有原站分数即能固定映射，不需逐题AI；无分题才可独立估值。`format_problem_ratings` 统一通过/放弃双分数文案。
- `contest_config.py`：超管私聊 `/contest name:... times:YYYY/MM/DD,HH:MM difficulty:[1,1,1,1,1]`，默认 60 分钟、罚 5 分钟，北京时间。例子从 `ALGOQUEST_CONTEST_HELP_EXAMPLE` 读取。
- `contest_store.py`：SQLite、唯一比赛名、自动 ID、管理员选中/增删/重试；管理员列表为文字并按 AQ 难度排序。开始时仅洗牌一次、快照赛前 Rating；墙钟到开赛时间即锁配置，不等轮询。
- `contest_problems.py`：CF/AT 随机混选，仅 AQ 参与分组。有分题统一固定映射，无分题才进行内容估值。准备完整题面后才置 scheduled，比赛素材隔离于练习清理目录，比赛题目难度固定。
- `bot/plugins/contest.py`、`contest_play.py` 已包含报名/私聊提交/结算草稿。用户已要求继续实现完整Contest流程，包含默认15min封榜、群公告/PDF、无ID提交、ACM滚榜和改分。不得启动真实 Bot 或给 QQ 联系人发测试消息。
- 后续要求：选手只能私聊报名和交题；宽松判题，只返回最终 AC/未通过/暂未判定，不给提示；自己的同题同场链式引用；收件时刻计罚时，未通过不计罚时；不确定结果阻断结算并可重判；结算严格幂等零和，原文在最终结算持久化后清理。
- 数据在 data/contests/contests.sqlite3 与 data/aq_rating/ratings.sqlite3，不可混入会清理 Rating 的练习 users.json。改动跑 tests/test_contest.py、tests/test_rating.py 和全套 pytest；模拟仅用临时库/模拟输出，不修改真实选手数据。

### Contest 完整流程（2026-12-09）

- 最新明确规则：同Bot答题时段不重叠，SQLite BEGIN IMMEDIATE中检查；无ID /submit A 思路、/cur A 绑定唯一进行中的比赛，大小写A-Z/a-z共52题。/rank 和/ranklist 的比赛榜必须指定ID，空/rank保留练习榜。
- contest_config.py 新参数 frozen 默认15min（短赛取min(15,duration)），0禁封榜；比赛默认60min/罚5min，建赛示例同步.env及.env.example。初始个人Rating由 AQ_INITIAL_RATING 默认1500，SQLite保存比赛初始值和全账户赛前快照，/set rating改分不能追改该快照。
- contest_notices.py纯调度：创建、1d/1h/5min、开赛。只通知Bot实际加入且algo启用的群；后台0.5s触发，提醒窗口60s不补发过期倒计时。群发送和PDF/判题独立任务，不能在主调度循环里阻塞几分钟导致漏通知。
- contest_booklet.py复用预渲染PNG生成匿名分页A4 PDF（不重新调用AI）；长题优先空行切页、题号只A-Z/a-z，原题ID直到最终公开。Playwright本地文件加载，禁止远端资源；与PNG渲染共用_render_lock。QQ get_group_root_files/create_group_file_folder/upload_group_file 放contest子文件夹，filename比赛名.pdf。真实QQ测试仍禁止，文件API仅mock，真实本机PDF已验证。
- 第一条有效私聊提交自动参赛，0AC仍Rated；只预报名/看题不计。群里比赛/submit跨群累计两次DQ，每次MessageSegment.at(uid)，消息ID幂等不重复警告。DQ从榜单与Elo排除，未决记录不阻塞结算。普通聊天或无效标号不可误罚。
- contest_board.py：ACM整分钟首次AC+此前明确WA*penalty，未AC罚时0；封榜后只?N，隐藏AC/WA；resolve从当前榜尾选隐藏单元格，每步更新名次，每条间隔>=5s。pending事件/揭晓集/下次时间持久化；全部揭晓解榜，最终榜->原题IDs->Rating，只有published标志允许settle，绝不能提前加分。
- contest_play.py：有效参赛=实际提交且非DQ，引用同作者同场同题。首次AC之前的PENDING/UNCERTAIN都会阻止揭晓/结算，之后的无关未决不阻塞。只有超管赛后重判未确定提交；已公开禁止重判。结果发布后清原文，所有公告完成后清正文，保留成绩/幂等标志。
- bot/plugins/contest.py负责新/rating及超管/set rating，既有submit/cur/rank插件在练习权限判断之前分流比赛命令（私聊无需init），ranklist为rank别名。get_group_list只读缓存过滤Bot不在的群，公开消息按段确认并冻结正文以便失败重试。
- 测试：tests/test_contest.py旧契约已更新；test_contest_lifecycle.py含20人完整离线场、0AC/DQ/零和、通知/权限/封榜不泄露/发布顺序；test_contest_booklet.py含真实Chromium五页PDF、文件夹API与换服务器缓存路径。全部用临时库/合成输入，不跑真实启动、不发QQ、不调用真实AI。

### Contest 审计修复（2026-12-10）

- 用户已确定：上一场正式结束到下一场开始至少30分钟，在建赛的BEGIN IMMEDIATE事务中双向检查，恰好30分钟允许；删除释放时间段。滚榜/结算能否在间隔内结束由用户安排，不自动延迟已经公告的开赛时间。
- contest.py用_judge_jobs/_judge_rows跟踪每条私聊和重判任务；等待用户锁后再次检查持久化资格。AC事务中将同人同题后续PENDING/UNCERTAIN置CANCELLED、清正文并取消对应子任务，不发额外判定、不计WA；更早的UNCERTAIN保留，可能影响首次AC与罚时。DQ取消该选手在本场的任务，删赛取消全场准备/判题/维护/PDF。真正的调用方/关机取消继续抛CancelledError、保留UNCERTAIN，不能触发AI fallback或将CANCELLED复活。榜单忽略CANCELLED。
- contest_delivery.py持久化每场/每群/文字或PDF通道的失败计数、重试时间、暂停和创建者告警确认。默认实际失败3次暂停本场该通道，重试间隔30秒、单次API超时10秒；.env与示例均可配置。成功完整发送事件才清连续失败数，分段成功不能清计数。暂停群视为不阻塞发布，但绝不冒记送达或DQ选手。超管私聊skip-group/resume-group可同时暂停/恢复两个通道，恢复从当前滚榜进度继续，完成后只补最终公开结果。告警异步重试，创建者离线不阻塞Rating。
- failed不再发倒计时，失败公告按preparation_attempt区分；retry成功可发恢复公告。滚榜完成后禁止补发开始封榜。/contest del（别名delete）存在且可重复调用；取消公告待办持久化并能在重启后补发，赛程/榜单不显示已删比赛。已结算Rating不回滚，未结算不再结算；删除清无用正文，不删除成绩/幂等审计记录。
- 回归测试用临时数据库/模拟Bot/模拟AI覆盖并发AC、重判、DQ/删赛、关机取消、故障群、分段与超时、恢复、异常公告、30分钟排期；禁止启动真实Bot或给真实QQ/AI发测试请求。
- 仍需真实环境联调：SnowLuma临时私聊、群文件上传、真实AI比赛评审、桥接断线恢复。可后补的管理体验：改比赛时间/时长/封榜参数、撤销DQ、人工更正AC/WA；已结算比赛作废与重算需另定规则。

### 个人消息与收藏

- `bot/services/message_refs.py`：统一读取事件自带引用或 `get_msg` 返回的 CQ 字符串/消息段数组，不下载附件。
- `bot/services/emoji_rename.py`：沿用原地址/标识，设置 `summary` 和 `sub_type=1`；只构造重发消息，不持久化表情。客户端预览需联机核验。
- `bot/services/stars.py`：校验 CF/AT 题号、解析题号/链接，使用 SQLite 按用户持久化收藏及机器人题解消息关联；多用户独立、重复添加幂等。
- `bot/plugins/problem_random.py::send_solution_image()` 发送成功后记录题号和消息 ID，供纯图片题解的 `/star` 引用识别使用。
- `bot/services/ping.py`：读取同组 `ALGOQUEST_PING_IMAGE_ENABLED/PATH/SUMMARY`，个人图片在 `source/ping.png`，不放进服务器运行数据目录。示例默认关闭，个人 `.env` 可开启。
- 改动以上功能后运行 `tests/test_stars.py`、`tests/test_emoji_rename.py`、`tests/test_ping.py`、`tests/test_personal_commands.py`。

### 会话配置与提醒

- `bot/plugins/session_admin.py`：处理 Bot 自身发出的 `/init`、`/config`，其他自身消息直接忽略，防止回环。群内明确 @Bot 时私聊通知所有超管。
- `bot/services/self_events.py`：注册 OneBot `message_sent` 私聊/群聊模型；SnowLuma 自发事件可不含 font。私聊必须从 target_id 取被授权者，不能用 Bot 自己的 user_id。
- `bot/services/group_config.py`：保留 groups.json，私聊权限独立保存至同目录 private.json；所有功能开关通过 config_for_event 选择会话。部分 `/init` 保留未指定字段，私聊默认放弃票数 1。
- `bot/services/config_commands.py`：群与私聊共用配置回复逻辑。`/config` 回复必须以说明文字开头，不能直接以 `/init` 开头，否则开启自身上报后会把回复当作管理命令。
- `bot/services/mention_notifications.py`：使用 original_message 读取被适配器移除的真实 @ 段，按 Bot/群/消息 ID 去重，逐个发送私信；不要把普通私聊授权当作超管身份。
- 新功能需在 SnowLuma 的 WS 客户端开启 reportSelfMessage。改动后跑 tests/test_session_admin.py、tests/test_group_config.py、tests/test_basic_help.py，测试不得给真实 QQ 联系人发消息。

### 一键部署

- problem_startup.py管理后台题库预热任务，main.py启动不再等待网络抓题/翻译；QQ与HTTP先连接，缓存按原服务锁串行补齐，关机取消预热并传播取消到AI/HTTP。迁移与统计修复仍在首轮预热前执行。首次部署的AQ分组可能淘汰少数旧档位缓存，不能因此卡住整台Bot的消息连接。测试test_problem_startup.py覆盖不阻塞、幂等启动、关机取消和异常。

- 最新部署授权（2026-12-10）：用户要求提交/推送更新、同步服务器并直接修改所需托管服务。允许在 /home/ubuntu/AlgoQuest 更新依赖、改systemd入口和实际重启Bot验证；保留服务器.env中的凭据、data和SnowLuma登录状态。不向QQ联系人发送测试消息，不把.private/或本地同步凭据放进Git；普通同步仍不传.private。先前“不得启动真实Bot”的限制针对离线开发测试，本次实际部署按用户明确授权执行。

- `scripts/run_bot.py`：systemd/WinSW统一入口；每次托管启动/自动重启先执行startup_errors（解释器、.venv、pip check/模块、只读配置、离线Chromium），通过后runpy同进程运行main.py，失败退出2并写托管日志，不能在启动检查联网下载或接QQ/AI。部署时另外预取MathJax；手工直接运行main.py不经过此入口。
- `deploy.sh`：Ubuntu/Debian + systemd，托管 Bot/SnowLuma、实时安装输出与 journal；支持只看计划、复用 SnowLuma、明确重置项目 data/venv、卸载托管。
- `deploy.ps1`：Windows WinSW Bot 服务 + 与 QQ 同会话的 SnowLuma 登录计划任务，实时跟随两个程序日志。不能将 QQ bridge 改成 Session 0 服务。
- `scripts/deploy_support.py`：runtime-check在停服务前验证Python>=3.11与venv/ensurepip/SSL/SQLite、现有.venv的版本/平台/基础解释器；不兼容需显式--rebuild-venv/-RebuildVenv。dependency-check在pip安装后验证pip check与运行模块导入，不启动Bot、不读凭据或联网；另含配置检查、systemd/WinSW模板、真实浏览器检查、限定范围重置。Linux优先3.12，可从已配置apt源安装兼容版；Windows缺兼容版用winget安装3.12。两个脚本保持11步实时进度，最低版本与pyproject.toml/README同步。
- `scripts/snowluma_support.py`：官方源失败后使用指定备用 `https://git.hoshizukimio.com/HoshizukiMio/SnowLuma`，完整包选择、SHA-256 校验、安全解包、复用登录目录、WebUI/SSH 链接。
- 安装脚本默认保留 .env、data、source、SnowLuma 登录状态；仅显式 reset 选项可删除项目 data/venv。未运行真实安装时应说明只验证了语法/计划/模板，不能声称已在本机安装服务。
- 改脚本后运行 `tests/test_deployment.py`、`bash -n deploy.sh` 和 PowerShell 解析器检查，避免在开发机安装或停止真实服务来做测试。

## 改动约定

- 新功能优先放 `bot/plugins/`，业务逻辑放 `bot/services/`。
- 改判题/题解后务必跑 `tests/test_submission.py`、`tests/test_tutorials.py` 和 `tests/test_solutions.py`。这些测试固化了当前契约，若你有意改契约，同步更新测试并在 commit 里说明。
- 外部调用（DeepSeek、OJ 抓取）一律走 service 层并可配置超时；不要在插件里直接发 HTTP。
- 不要把 API Key、带 token 的图片链接写进日志、聊天或仓库。
- `.env` 不入 Git；新增配置项同时更新 `.env.example` 和 README。
