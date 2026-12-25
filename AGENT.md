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

### 两站统一翻译

- `translation_style.py` 定义CF/AtCoder共享规则，`source/translation_examples.json` 保存4组6.1 Sol medium生成并经题意校对的原文/译文。`_build_translation_prompt`把全部示例与最后的当前题面分开；GPT和DeepSeek回退使用相同提示词。人物名换成《白圣女与黑牧师》角色名，同人同名，不合并不同人物；编号群体/变量/代码/输入输出字面量不改，场景、物品和条件不改。章节顺序统一题目描述/输入格式/输出格式/数据范围/说明，保留约束作用域与结构标记。
- 只影响新翻译，不提升RENDER_VERSION或清除当前/预备题与正文缓存。生成例子的真实GPT请求仅是用户本次授权的手工工作，不能加入pytest；离线回归用MockRPC/MockTransport，覆盖同一份few-shot传入两条路由、人物/字面量区别和标记保留。新增示例只保存原题文本和译文，不提交整页HTML、账户或抓取凭据。

### 参考题解与图片输出

- bot/services/tutorials.py：洛谷登录 Cookie 只从 .env 读取；按 ?orderBy=time 最后一页最后一篇选取，缓存正文与配图。失效时回退已有缓存/官方参考。
- bot/services/solutions.py：复用 Markdown → blocks → HTML → PNG 管线；保留引用配图位置，未引用的参考图放附录。配图缓存与最终 PNG 缓存独立，不记录 Cookie。
- bot/plugins/problem_random.py::send_solution_image()：放弃、提交通过及强制通过共用图片发送。

### /submit 判题

- 引用 `bot/services/submission_refs.py`：只记录实际接收的提交，以作者、会话和题目快照核验整条链；原文增量 + 父消息 ID 持久化到 references.sqlite3。换题即时清理，后台 60 秒清理，TTL 24 小时/总量 1000 条；最多 20 层、合并 48000 字符，不读取任意 QQ 聊天。测试 tests/test_submission_refs.py 覆盖引用隔离和清理，禁止对真实 QQ 发测试消息。
- 逻辑 `bot/services/submission.py`：
  - `record_submission_result` 只记录提交/解题数，不再有 RatingUpdate 或加分算法；`SubmissionUpdate` 用于返回计数。旧 users.json 的积分字段在规范化时递归删除，保存时也不会恢复。
  - `bot/services/practice_migration.py` 在首次启动迁移统计并清理旧榜单/题解 PNG，保留题面、题库和参考配图。不要靠清空全部 data 或提升题面 RENDER_VERSION 来迁移。题库内部 rating 用于选难度，不能删除。
  - 多段 submission 按时间合并，后文明确修正优先；公开反馈用简短口语，不泄露题解。系统提示默认倾向通过，仅要求关键观察和一条正确实现路径，不要求样例、证明/证明轮廓或实现细节；复杂度最好有，未写可估算。
  - 机械门槛在 `_parse_review_payload()`：只有核心核验项被显式 `FAIL` 才拦截；`UNKNOWN`/空/缺失视为「未被推翻」；REVIEW_THRESHOLDS中练习score/confidence均≥0.4、比赛均≥0.3，profile必须同时传入prompt和parser；accepted属性只读已归一化verdict，不可再叠加固定阈值；`checks` 整体缺失记 UNCERTAIN。
  - 要调宽严度：改 prompt 的倾向描述 + `_parse_review_payload` 的 `core_fail_keys` / 阈值。对应测试在 `tests/test_submission.py`。

### Contest / Duel Rating 核心

- 最新用户规则（2026-12-11）：Rating以绝对Perf为主，再加−300到+300的ACM名次附加分。rating.py保留原Perf估计（题目难度/二元AC），performance_rating_update用w=.2+.4*g/(g+2800)、g=|Perf−赛前Rating|平滑调整，差400时25%、渐近20%/60%；名次加成300*(N+1−2r)/(N+3)，r为并列占用位置平均值，3人场首尾±100，单人/全并列0。两个分量分别按半数远离零四舍五入，最终整数相加；不做CF seed/抗通胀或零和修正。已有历史结算和真实账户不得自动重算。
- 排名比较通过数降序、总罚时升序、最后一次首次AC的收件时刻升序，三项同则并列；未AC题的时间/失败次数不影响Perf。封榜的隐藏成绩和最后AC时刻不能进入公开榜。
- 普通rank由ranklist.py聚合练习过题计数与当前Bot的contest_accounts：AQ Rating降序，接着IMP/H/M/E/CI向量降序；默认初始500。练习users.json不存Rating，看榜不创建账户；排除Bot自身，不串其他Bot账户。
- /set rating UID integer改分；/set rating all [integer]统一重置所有已知练习/评级用户，省略值使用当前默认分，同时持久更新contest_rating_defaults与未开始场次默认分，原子操作并留审计记录，不更改已开始比赛的快照。已结算比赛删除不回滚分数。
- rank:self为大头像、用户名、AQ分数、名次、总通过数及五档数量的信息卡；rating_colors.py按AQ五档为分数着色。user_names.py只使用QQ用户名（get_stranger_info.nickname / sender.nickname），不使用群名片；10min缓存保存于data/users/names.sqlite3。提交时同步记录事件用户名，不为查名字阻塞收件/判题顺序。
- 测试test_rating.py、test_contest_v2.py与完整pytest；scripts.simulate_rating跑20人、2/20/200人和100场离线模拟，不能写真实玩家数据或调用真实QQ/AI。

### AI订阅路由与私有目录（2026-12-11恢复）

- 用户已要求恢复GPT订阅接入：ai_router.py通过官方Codex app-server把翻译、练习/比赛判题、题解、无分题估值和搜索统一路由。默认模型gpt-6.3-astra、xhigh，GPT_ENABLED、模型/思考强度、额度阈值/超时和GPT_HTTP_PROXY可配置；额度默认保留10%，不足/未知/未登录/错误回退DeepSeek。两种模型使用同一份最新口胡prompt和profile阈值，不能还原成旧证明验收。
- Codex账号在.private/codex，启动强制ChatGPT认证与file存储，子进程剥离API Key，不使用API账单或额外credits绕过额度。普通任务使用独立临时无工具线程；/ask只开放原生联网搜索，仍禁止项目读取、命令和MCP等其他工具。未知工具事件拒绝并回退。原始错误/认证内容不可写日志。
- scripts.ai_setup支持install-codex/login/logout/switch-account/status/quota/test，默认设备码，--browser回调登录。status只读本地状态，quota只查额度，test才发一次短请求。不能自动登出用户当前CLI账号，也不要把真实推理当作自动测试；tests/conftest默认GPT_ENABLED=false，GPT测试使用MockRPC。
- .env、data、.private、.sync_vlab始终不进Git；账号不上传服务器，普通同步始终排除.private；用户明确授权时仅单独传代理二进制与node.json。ai_proxy.py负责项目代理自动启动；仅回环HTTP端点，进程启动锁与双重端口检查，私有配置/日志600，不能打印节点信息或杀占用端口的未知进程。用户已明确授权此次仅代理上传服务器，不含账号。服务器从官方源独立安装Codex，并由用户在服务器目录单独登录。保留.private/backups用户归档。
- 相关测试tests/test_ai_router.py、test_ai_setup.py、test_submission.py、test_tutorials.py、test_solutions.py覆盖路由/额度/取消/隐私边界与口胡新阈值；不向真实QQ发测试消息。

### AQ 与建赛（当前阶段）

- 用户最新决定：CF/AT 固定映射到 AQ，不使用比赛结果修正题目难度。`bot/services/aq_rating.py` 使用固定单调分段映射，比赛结果不修正题目难度。`source/aq_difficulty_seeds.json` 的 23 道是内容估计，不是测量统计，不声称高难题已完整求解。原站分数保存在 `source_rating`，同题源相同原站分数必须同AQ值；禁止逐题AI评估覆盖有分题的公式。默认拟合锚点在 source/aq_rating_mapping.json，可用 AQ_RATING_CF_ANCHORS / AQ_RATING_AT_ANCHORS 替换。仅无原站分数的题允许内容估值。
- 两站练习分组共用 `.env` 的 `AQ_RATING_*`，原 `CF_RATING_*` / `AT_RATING_*` 不再生效。题库有原站分数即能固定映射，不需逐题AI；无分题才可独立估值。`format_problem_ratings` 统一通过/放弃双分数文案。
- `contest_config.py`：超管私聊 `/contest name:... times:YYYY/MM/DD,HH:MM difficulty:[1,1,1,1,1]`，默认 60 分钟、罚 5 分钟，北京时间。例子从 `ALGOQUEST_CONTEST_HELP_EXAMPLE` 读取。
- `contest_store.py`：SQLite、唯一比赛名、自动 ID、管理员选中/增删/重试；管理员列表为文字并按 AQ 难度排序。开始时仅洗牌一次、快照赛前 Rating；墙钟到开赛时间即锁配置，不等轮询。
- `contest_problems.py`：CF/AT 随机混选，仅 AQ 参与分组。有分题统一固定映射，无分题才进行内容估值。准备完整题面后才置 scheduled，比赛素材隔离于练习清理目录，比赛题目难度固定。
- `bot/plugins/contest.py`、`contest_play.py` 包含报名/私聊提交/结算完整流程。用户已要求继续实现完整Contest流程，包含默认15min封榜、群公告/PDF、无ID提交、ACM滚榜和改分。不得启动真实 Bot 或给 QQ 联系人发测试消息。
- 后续要求：选手只能私聊报名和交题；宽松判题，只返回最终 AC/未通过/暂未判定，不给提示；比赛不支持新引用提交，每次只判本次正文；收件时刻计罚时，未通过不计罚时；不确定结果阻断结算并可重判；结算严格幂等，采用Perf调整加有界名次加成，原文在最终结算持久化后清理。
- 数据在 data/contests/contests.sqlite3 与 data/aq_rating/ratings.sqlite3，不可混入会清理 Rating 的练习 users.json。改动跑 tests/test_contest.py、tests/test_rating.py 和全套 pytest；模拟仅用临时库/模拟输出，不修改真实选手数据。

### Contest 完整流程（2026-12-10更新）

- contest_store.py为每场分配永不复用的内部id，public_id对外显示C000001。用户删除可结束场次；回收最小空闲public_id，但旧记录/结算不挪用。外部输入由resolve_id解析到内部id，任务、资产、提交、审计使用内部id。deletion_target按Bot/作者/消息ID去重，重发旧删除命令不能删掉复用编号的新场。/contest list all限超管，包含已结束的未删除比赛。
- 两场正式答题时段至少间隔30分钟；不自动延迟公告时间来等滚榜。建赛默认60min/罚5min/最后15min封榜（短赛取min，0不封）；CF/AT按AQ固定映射混选。管理员题单文字排序；开赛一次性随机正式顺序A-Z/a-z，私聊/current A、/submit A 思路，无需init。群内交题@提醒，第二次DQ，重复事件幂等。
- prepare_problem只准备语义正文/样例/原题插图，不先渲染PNG。比赛资产隔离在contests/assets；私聊cur按正式字母渲染匿名statement-v2.png，去掉题源、难度、模型页脚。contest_booklet.py把所有正文直接排为一份A4 HTML并输出booklet-v2.pdf，公式用缓存MathJax SVG，文字可选取；仅题目原有插图为位图，不拼接整张题面截图。旧缓存正文可升级，旧v1 PDF不作为新版本命中。
- 群文件contest/比赛名称.pdf上传记录file_id/busid/folder；删除比赛后台删除对应群PDF及本地booklets目录。新文件按精确ID删除，旧无ID文件需上传时间及实际PDF内容hash匹配，避免误删重名新文件；清本地PDF前持久化hash供重试。删除失败有持久化退避和创建者告警，不因单群失败卡住其他比赛。
- contest_board.py保持ACM冻结/持久化滚榜：+0表示无失败的AC，未AC罚时0；隐藏提交只显示?N。滚榜仍是文字、每条至少5s，从榜尾逐步揭晓；最终榜和Rating结算改图片，由contest_render.py经共享HTML渲染器生成彩色表格，昵称从user_names获取。去掉ACM规则行和符号说明段。
- avatars.py统一QQ头像下载，仅内存、最多并发6、批次8s、每图1MiB/2048边长；失败/非法UID用占位图。比赛榜/结算图嵌入52px PNG data URI，总榜和个人卡复用同一下载服务；pytest默认Mock头像，不允许真实QQ网络。结算拆分表现调整/名次加成/合计；旧记录无分量时显示破折号，不重新计算旧分。现有图片过期/公告正文清理保持不变。
- 发布顺序仍是最终榜图片→原题ID文字→Rating结算图片→个人结算图片；只有published允许幂等结算，不提前加分。图公告的HTML/路径/summary与每群送达标志持久化，重试不改冻结正文。所有SQL只保存必要成绩和确认，结算/DQ/删除清原始提交正文。
- 同人同题AC后原子取消更晚PENDING/UNCERTAIN并终止对应子任务，不发额外判定、不计WA；更早未决仍可能影响首次AC与罚时。DQ取消该人本场任务；删赛取消准备/判题/维护/PDF。真正调用方/关机取消传播CancelledError并保持UNCERTAIN，不能把CANCELLED复活。
- contest_delivery.py对文字/PDF/删除PDF分别持久化失败计数、重试时间、暂停与告警确认；默认失败3次暂停对应群本场通道，30s退避、API超时10s。skip-group/resume-group不取消参赛资格；恢复从当前进度继续。失败准备不发倒计时，重试成功恢复；滚榜完成不再补发开始封榜。
- 回归只使用临时数据库/合成输入/模拟Bot；真实Chromium PDF和榜单已纳入测试。部署授权见下方一键部署；禁止用真实QQ发测试消息。

### 个人消息与收藏

- `bot/services/message_refs.py`：统一读取事件自带引用或 `get_msg` 返回的 CQ 字符串/消息段数组，不下载附件。
- `bot/services/emoji_rename.py`：沿用原地址/标识，设置 `summary` 和 `sub_type=1`；只构造重发消息，不持久化表情。客户端预览需联机核验。
- `bot/services/stars.py`：校验 CF/AT 题号、解析题号/链接，使用 SQLite 按用户持久化收藏及机器人题解消息关联；多用户独立、重复添加幂等。
- `bot/plugins/problem_random.py::send_solution_image()` 发送成功后记录题号和消息 ID，供纯图片题解的 `/star` 引用识别使用。
- `bot/services/ping.py`：读取同组 `ALGOQUEST_PING_IMAGE_ENABLED/PATH/SUMMARY`，个人图片在 `source/ping/`，不放进服务器运行数据目录。示例默认关闭，个人 `.env` 可开启。
- 改动以上功能后运行 `tests/test_stars.py`、`tests/test_emoji_rename.py`、`tests/test_ping.py`、`tests/test_personal_commands.py`。

### 会话配置与提醒

- `bot/plugins/session_admin.py`：处理 Bot 自身发出的 `/initialize`、`/configuration`，其他自身消息直接忽略，防止回环。群内明确 @Bot 时私聊通知所有超管。
- `bot/services/self_events.py`：注册 OneBot `message_sent` 私聊/群聊模型；SnowLuma 自发事件可不含 font。私聊必须从 target_id 取被授权者，不能用 Bot 自己的 user_id。
- `bot/services/group_config.py`：保留 groups.json，私聊权限独立保存至同目录 private.json；所有功能开关通过 config_for_event 选择会话。部分 `/initialize` 保留未指定字段，私聊默认放弃票数 1。
- `bot/services/config_commands.py`：群与私聊共用配置回复逻辑。`/configuration` 回复必须以说明文字开头，不能直接以 `/initialize` 开头，否则开启自身上报后会把回复当作管理命令。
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

## 2026-12-10 队列、赛后过题和缓存

- /queue仅超管私聊可查，judge_queue只留活跃任务元信息，练习finally/比赛done callback移除。模型锁前显示准备/等待，实际AI槽位后才标判题中。权限不可回退给普通群管理员。
- 正式命令集中commands.py，至少三字母无歧义前缀；current/ranklist/initialize/configuration/delete为完整用法。难度缩写chk/esy/med/hrd/imp，图中MED替换MID，旧ci/mid/单字母不用。self_events同步使用matches_command避免自身配置失效。/help三权限层，超管才显示queue与全局改分/建赛配置。
- 比赛begin_submission与插件两层拒绝reply_id，新提交parent_id恒空；旧链仅供已存记录恢复。finalize_settled_contest调用submission.record_contest_passes，把AC按题源/难度加至users.json。contest_passes台账与计数同次原子保存，SQLite solved_imported最后确认；重试幂等，不能赛中加分或改比赛结果。Bot连接补入已结算历史AC。测试必须隔离USER_STATS_PATH。
- image_cache每60s清理生成PNG（默认TTL300s）及参考图（1d），总上限256MiB且保留最近30s上传图；只删限定目录中的图片，不跟随符号链接，不碰source/、PDF、JSON正文或数据库。主程序API发送前touch图保护上传；get_current保留语义元数据，send_problem_image通过ensure_problem_image离线恢复过期PNG，不能因清图重新抓题/调用AI。维护不把缺少可重建PNG当成缺题。

- 2026-12-11修复：图片过期不可被_is_complete_rendered_problem判成缺题。完整性仅看正文；image_cache固定保护各题源cur_state/next_state图片，TTL与容量均不能淘汰。参考test_image_expiration_never_replaces_active_or_buffered_problem，CF/AT重复清图+两类补题及意外PNG丢失均不得改题号或调用_build_random_problem。

- /ping图片目录source/ping/，ping-001.png和ping-002.png每次random.choice；追加同格式编号文件即自动扩展。ALGOQUEST_PING_IMAGE_PATH支持目录/旧单文件/HTTP URL，空目录回退pong；原source/ping.png已改名，不可清理source资源。

- 2026-12-11口胡标准更新：只看关键观察+正确实现路径，复杂度可估算；不再要求样例/额外数据/任何证明细节。output_schema去掉samples/extra_tests/proof及其文字输出，旧这些FAIL不可否决。核心FAIL仅understanding/key_observation/implementation_path/key_logic/complexity（后者只指明显超限）；参考test_submission的分模式门槛、历史字段忽略与实际profile传递测试。禁止以未写证明/样例/细节降低分数。

- ai_setup联网操作前ensure_proxy，status/logout不启动代理；CodexRPC在本机有登录后也先通过to_thread恢复代理。AI_PROXY_AUTOSTART示例默认false、个人/服务器true；pytest隔离为false，代理测试用假进程/节点。普通同步仍排除.private，不可因为本次单独授权把整个私有目录或GPT认证文件上传。

- GPT默认全用6.3 Astra xhigh，比赛默认直接GPT优先。可选CONTEST_FLASH_FIRST_ENABLED=true恢复旧混合模式：Flash首判0.4/0.4，无明确核心FAIL可直接AC；否则仅把原始题面/提交/参考交GPT复核（比赛仍0.3/0.3），不夹带Flash意见。GPT不可用直接复用首判归一化结果，不能重复DS调用或按0.3重判Flash低分AC。取消传播；Flash默认30s超时可交GPT。test_contest_hybrid_judge覆盖。用户明确授权这次实测延迟，记录在.private/verification，不得把真实AI调用加入pytest。

## 2026-12-11晚公式、脚注、题解和私聊榜

- 取消GPT跨请求冷却；GPT_TIMEOUT_SECONDS默认/个人/服务器为300，quota仍15。CodexRPC.stage区分代理/初始化/账号/额度/thread/turn/model_response；日志仅安全异常类型、阶段和耗时，不打印原始错误/认证内容。手工短调用出现90s超时和13.22s成功；不能假定代理永远不可用或账号失效。
- 新题面不显示模型脚注，空footer不生成横线；真实模型保存在translation_model，obfuscation=deepseek仅旧启用标记。行内[IMG]在段落/列表/note内按顺序恢复data URI并核对数量，AI纯文本只保留[image]避免base64膨胀。CF482C的11处缺图只修正文和PNG，不换题、不提升RENDER_VERSION或清状态。
- 数学源码必须HTML转义，CF297E参考$x<y$曾被当成标签吞文；题解使用_sanitize_block_math，MathJax merror拒绝缓存。source/translation_examples.json含原4题配套Sol high题解，固定四段，不输出代码/伪代码。无缓存或缓存带代码时统一调用AI补全参考；禁止直接渲染参考代码。保留引用图和附录图。DS题解回退最多12288输出token并检查截断。
- 只有超管私聊try_rank传reveal_frozen=True，完整实时榜不标最终榜；普通私聊及所有群消息仍封榜，不能改变revealed/published或结算。四种身份/会话组合有隔离回归。所有自动测试模拟AI/QQ，真实生成示例仅限用户本次授权的手工步骤。

## 2026-12-25 AI问答 /ask

- 最新用户要求：主命令/ask，保留/search兼容，移除/sea与/se；会话配置显示ask，旧search_enabled存储和search:enable输入兼容，不能重置现有权限。全部AI沿用当前.env模型，不因更新覆盖用户刚切换的模型。
- 问题与附件直接交给模型。仅 /ask 第一轮启用 Codex live web_search 和 high 搜索上下文。普通问答可直接回答。GPT 用 web_task 或 web_unavailable 表示需要查证，找附件却没有地址时也转交。DeepSeek 接收原问题、附件及查证任务。GPT 关闭工具后整理一次，保留附件。整理失败复用已有结果，禁止循环调用。
- DeepSeek Flash 在 /chat/completions 的 tools 中声明 deepseek_web_search 和 deepseek_read_url，不能同时传 web_search_options 或 JSON response_format。兼容普通 Markdown 和 JSON，日志只记录工具次数。不要增加服务器预检索、网页挑图、命令、文件或 MCP 工具。
- main.py 启停 bot/services/codex_update.py 的后台任务。启用 GPT 时默认每 24 小时只检查项目自带的 Codex，使用官方 npm 稳定版。检查时间保存在 .private，安装时必须同时提取和校验 codex 与 codex-code-mode-host，缺少后者会导致 Astra 无法原生搜索。替换主程序失败时恢复旧的辅助程序。手工安装走相同逻辑。设置 GPT_CODEX_AUTO_UPDATE=false 可关闭。
- GPT超时默认600秒，输出接收上限200000字符；问答最多24000字。额度保留和取消逻辑不变。示例source/ask_examples.json同时传两模型，含普通计算、解释、GIF抽帧、不可联网时图片请求和缺少信息的提问；pytest只模拟，真实手工探针放.private。
- 答案图启用 fit_content，按实际排版高度截图，不附来源与编号，保留数学/代码中的方括号；原有图片按位置嵌入，GIF为静态预览。最多5个图片/GIF/视频用一次合并转发；没附件明确提示。ask_media验证真实媒体格式，GIF保留原始动画，视频通过ffprobe验证；不爬网页或补搜图片。
- 引用及直接输入的GIF/视频均抽帧：默认GIF20MB、视频50MB/300秒、每个8帧、总24帧/5附件；只读画面，无音轨识别。必须把抽帧/音轨限制告诉AI；超大/超长/解析失败清楚反馈。FFmpeg使用无shell argv、仅file/pipe协议，临时文件与子进程在完成/取消后清理。不向真实QQ发测试消息。
