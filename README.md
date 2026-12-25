# AlgoQuest

基于 NoneBot2 + SnowLuma 的 QQ 机器人项目。提供 Codeforces / AtCoder 随机算法题与判题功能。

部署入口：[Windows / Linux 一键部署](#一键部署windows--linux)。

## 作者

<table>
  <tr>
    <td width="92" align="center">
      <a href="https://github.com/Rosaya-qwq">
        <img src="https://github.com/Rosaya-qwq.png?size=160" width="72" height="72" alt="Rosaya-qwq avatar" />
      </a>
    </td>
    <td>
      <strong>Fish Fin Fan</strong><br />
      <sub>@Rosaya-qwq</sub>
    </td>
  </tr>
</table>

- GitHub: [Rosaya-qwq](https://github.com/Rosaya-qwq)
- Email: [fishfinfan@mail.ustc.edu.cn](mailto:fishfinfan@mail.ustc.edu.cn)

## 当前功能

- `/mines`（`/min`）在启用扫雷的群中用图片解题，支持报安全格、标雷和多选高亮。见[扫雷娱乐功能](#扫雷娱乐功能)。
- `/ping`：检查机器人是否在线；默认返回 `pong`，可在 `.env` 中配置为发送个人图片表情包。
- `/help`：查看当前指令和各难度 rating 区间。
- `/giveup <codeforces|atcoder> <难度>`：在当前群 `algo:enable` 时可用，普通群成员按本群 `giveup:count` 投票放弃当前题；全局超管和本群群管理可直接放弃。放弃后揭示原题名称、链接和简要题解，然后刷新下一题。命令缩写统一见下文；旧 `/random` 已移除。
- `/add <uid>` / `/remove <uid>`：管理员维护黑名单，黑名单用户不能使用机器人指令。
- `/delete <uid>`：超级管理员删除某个用户在榜单中的所有数据。
- `/current <codeforces|atcoder> <难度>`：在当前群 `algo:enable` 时可用，重新发送当前难度的题面图片，避免题面被聊天记录刷走。
- `/submit <codeforces|atcoder> <难度> <题解描述>`：在当前群 `algo:enable` 时可用，提交当前难度题目的题解描述，由 DeepSeek 进行思路评审，只记录提交次数和各难度解题数。
- `/pass <codeforces|atcoder> <难度>`：在当前群 `algo:enable` 时，本群群管理或全局超管回复用户提交消息，强制通过当前题；不能手动输入 uid，一血已产生时无效。
- `/ranklist`：在当前群 `algo:enable` 时可用；`rank:self` 时普通用户只能查看自己，`rank:all` 时全体可查看全体排行榜，本群群管理和全局超管始终可查看全体。图片包含头像、用户名、uid、总通过数和五档难度通过数。
- `/emoji <表情或ID>`：在当前群 `emoji:enable` 时可用；全局超管任意时刻可用。给本条消息贴同款 QQ 表情；如果引用某条消息，则只给被引用的消息贴表情。群成员单独发送一个 Unicode 表情或 QQ 表情时，也会触发跟贴；全局超管发送 Unicode 表情且贴成功后会自动学习绑定。`/emoji 368` 这类数字会直接作为 SnowLuma / OneBot 表情回应 ID 尝试贴上，不可用时返回“表情不可用”。手动给某条消息贴表情时，机器人会尝试给同一条消息贴同款表情；失败时静默。`/emoji <表情>=<ID>` 可以绑定 Unicode 表情与贴表情 ID，`/emoji <表情>!=<ID>` 删除绑定；绑定左侧必须是单个 Unicode 表情，右侧必须全为数字，变体选择符会被规范化去重。未绑定 Unicode 表情会尝试用 Unicode 十进制码点作为 ID，贴成功后自动绑定。
- `/initialize <algo:enable|disable> <rank:self|all> <giveup:count> <emoji:enable|disable> <mines:enable|disable>`：超级管理员或 Bot 自身账号修改当前群/私聊配置。扫雷开关仅限群聊。支持只传部分项，例如 `/initialize algo:enable`，省略项保持原值。新群和未授权私聊默认各功能关闭。
- `/configuration`：查看当前群或私聊配置，附带可直接复制的初始化命令。超管私聊查询时显示所有群和好友的配置。
- `/emoji <名称>`：引用单张图片或表情包，使用指定名称作为 QQ 预览摘要重发。例如引用图片发送 `/emoji 1`。引用普通文字时仍按原有规则贴表情回应。
- `/star`：查询自己的收藏题单；`/star [+|-] <题号>` 添加或移除，省略符号默认添加。也可引用含题号的题解发送 `/star` 收藏、发送 `/star -` 移除。

## @Bot 提醒与私聊授权

群成员在消息中明确 @Bot 时，机器人会**私聊通知 `.env` 中所有有效的 `SUPERUSERS`**，提示群名、群号，以及触发者的 QQ 用户名与 QQ 号。Bot 自己发出的消息不会触发提醒，同一消息重复上报不会重复通知；单个超管私聊发送失败不阻断其他超管。提醒不依赖该群 `algo` / `emoji` / `mines` 开关，黑名单仍按原有规则拦截；需确保 QQ/SnowLuma 允许向超管发私聊。

Bot 自己的 QQ 账号也可以直接修改配置，无需把 Bot QQ 加进 `SUPERUSERS`：

- 在群里用 Bot 账号发送 `/initialize algo:enable`，开启当前群的算法功能。
- **用 Bot 账号打开 A 的私聊，向 A 发送 `/initialize algo:enable`**，只授予 A 在私聊使用 `/current`、`/submit`、`/ranklist`、`/star`、`/giveup`、`/help`、`/ping` 的权限。
- 在 A 的私聊中发送 `/initialize algo:disable` 撤销其算法私聊权限；其他已配置项保持原值。
- 发送 `/configuration` 查看当前群或当前私聊对象的配置。普通用户只可查看自己的已配置会话，不能自行使用 `/initialize` 开通权限。

**前提：在 SnowLuma 连接此 Bot 的「WS 客户端」配置中开启“上报自身消息”（`reportSelfMessage`）。** 关闭时，Bot 程序收不到你用 Bot QQ 手动发送的命令。项目已支持 SnowLuma 的 `message_sent` 自发消息事件；私聊根据 `target_id` 确定接收者，字段缺失时不会误把权限授予 Bot 自己。程序发出的配置回复带有说明前缀，不会被回传后再次当成 `/initialize` 执行。

私聊权限按用户独立保存到 `data/group_config/private.json`，群配置仍保存在 `data/group_config/groups.json`。A 的私聊授权不会开启任何群功能，也不会授权其他人，更不会把 A 变成超级管理员。私聊默认放弃票数为 1，投票/冷却与其他会话隔离。题库、当前题目和榜单继续沿用原有共享机制。

超管在自己与 Bot 的私聊中发送 `/initialize algo:enable`，修改的是这段私聊的权限；给 A 授权应按上面步骤由 Bot 账号在 A 的聊天窗口中发送。

## 个人图片与题目收藏

### `/ping` 图片表情包

三个配置项放在同一段，便于测试和替换图片：

```env
ALGOQUEST_PING_IMAGE_ENABLED=true
ALGOQUEST_PING_IMAGE_PATH=source/ping
ALGOQUEST_PING_IMAGE_SUMMARY=pong
```

图片资源放在项目根目录的 `source/ping/`，与服务器运行数据目录分开。目录中统一命名为 `ping-001.png`、`ping-002.png`；每次 `/ping` 随机选择一张，可能连续抽到同一张。以后添加 `ping-003.png`、`ping-004.gif` 等即可扩展，无需修改代码或重启。支持 PNG、JPG/JPEG、GIF、WebP、BMP，自动忽略其他文件。`ALGOQUEST_PING_IMAGE_PATH` 也兼容原来的单个文件路径或 HTTP(S) URL。相对路径以项目根目录为准，也可填写绝对路径或 HTTP(S) 图片 URL。部署时将 `source/ping/` 连同代码同步，并在服务器 `.env` 中设置上述配置；`.env.example` 默认关闭图片模式。

发送使用 `image` 消息的 `sub_type=1` 表情包模式，`summary` 使用配置中的文字。修改配置后重启机器人。关闭开关、文件不存在或图片发送失败时自动回退 `pong`。最终显示尺寸由 QQ 客户端控制。

### `/emoji` 重命名预览文字

引用只有一张图片或表情包的消息，发送 `/emoji 1`，机器人会沿用原图片地址或表情包标识重发，并将 `summary` 设为 `1`。该功能沿用 `emoji:enable` 和超级管理员权限规则。名称为 1–80 个字符；引用多张图片会提示重新选择。

项目不会下载、收藏或建立表情文件缓存。普通图片及有图片地址的表情包按 `sub_type=1` 重发；仅有完整表情包元信息时使用原生 `mface`。SnowLuma/QQ 对 `summary` 的支持决定群聊外的最终预览效果，发送接口成功不能证明客户端一定采用该摘要；该效果需在 QQ 客户端测试。若图片地址失效或桥接拒绝消息，会明确提示发送失败。

### `/star` 个人题单

```text
/star CF2062A
/star + AT_arc017_1
/star -CF2062A
/star
```

收藏按 QQ 用户 ID 保存，同一用户在不同群共用一份题单，各用户互不影响；沿用 `algo:enable` 和超级管理员权限规则。重复添加不会重复记录，移除未收藏的题目不会影响其他用户。较长题单分条显示，包含题号与链接。

题号支持 `CF2062A`、`2062A`、`AT_arc017_1`、`ATabc350_a`、`abc350_a` 等写法，也支持 Codeforces、AtCoder 和洛谷原题链接；统一显示为 `CF2062A`、`AT_arc017_1`。校验题号格式，不联网确认题目是否存在。

引用题解发送 `/star` 默认添加，引用发送 `/star -` 移除。引用文本中出现多个不同题号时，要求直接指定一个。机器人会记录新发送的题解消息对应的题号，因此纯图片题解也可直接引用收藏，并支持机器人重启后识别。旧版纯图片消息没有关联记录且没有可读取的题号时，请直接输入题号。

收藏与题解消息关联保存到运行数据目录的 `stars/stars.sqlite3`，默认路径为 `data/stars/stars.sqlite3`。数据库只保存用户 ID、题号、收藏时间以及机器人的题解消息 ID；不保存引用图片及其下载地址。

## 扫雷娱乐功能

**每个群共用一局，默认关闭。** 超级管理员或 Bot 自身账号在群内发送 `/initialize mines:enable` 或 `/init min:enable` 开启，发送 `/init mines:disable` 或 `/init min:disable` 关闭。超级管理员可在群内直接使用。私聊不能开局、提交、重置或放弃。扫雷开关和成绩独立于算法练习、比赛和表情。

| 群内命令 | 用法 |
| --- | --- |
| `/mines` 或 `/min` | 查看当前棋盘。空闲时先随机抽规则，再抽边长，最后从匹配的记录中抽题。 |
| `/mines mode`（`/min mod`、`/mines 模式`） | 用一张图列出所有可单选的线索和场地规则，并举例说明 `+QE`、`#`、`&Q` 等写法。不开局，不改变当前进度。 |
| `/mines V`、`/mines QM` | 限定规则。组合可写 `QM`、`MQ`、`+QM`，也能输入 `#'`、`&'D'` 等标签。 |
| `/mines 5x5`、`/mines V 5x5` | 限定尺寸，边长 5 到 8。支持 `5X5`、`5×5` 或单写 `5`。 |
| `/min 8H 7D`、`/mines H8` | 选中一个或多个格子。坐标内不加空格，多个坐标用空格隔开。选中与报格分开发送。 |
| `/mines D 3 .`、`/mines 4 C *` | 句点报安全，星号报雷。A–H 始终为列，1–8 始终为行，顺序可交换，支持连写和批量提交，如 `/min D3 3E .`。 |
| `/mines 2B. C4*`、`/min D3 E3 . C4 C5 *` | 一次混报安全格和雷。每个符号作用于它前面一组坐标。只指出第一处有误的序号和坐标，整批保留原局。 |
| `/mines example E'`（`/min exa E'`、`/mines 示例 E'`） | 查看单条规则的合法布局和易错反例。可用 `/mines example V/Q/E'` 一次看三张图。省略规则列出可用标签。 |
| `/mines hint`（`hin`） | 高亮一个可证明的格子并给出结论，不代替玩家落子。 |
| `/mines reset`（`res`）、`/mines giveup`（`giv`） | 重置回本题开局或放弃并结束本局。放弃后不自动抽题。 |
| `/mines rank`（`/min ran`） | 图片榜按完成题数降序，同分同名次，每页 30 人。普通成员和群管理看本群榜，超级管理员看跨群总榜。 |
| `/mines help`（`hel`）、`/mines rules`（`rul`） | 查看操作说明和规则表。无效提交只简短提示原因。 |

开局只能限定规则和边长。题号仅用于标识棋盘。有进行中的题目时，指定新条件也只返回原局。要换题请先通关或放弃。左上角显示规则说明，左下角显示完整题目标识。所有棋盘都从黑色 A1 开始，黑灰交错。只有 M、N 等涉及颜色的规则才按底色区分雷。问号表示无数字的安全格。

**组合规则。** 棋盘顶部按字母分行说明规则，和 `/mines mode`、`/mines example`、`/mines rules` 的说明一致。例如 `LM` 分列 `[L]` 和 `[M]`，先按 M 给灰格的雷加权，再按 L 将计数结果加一或减一。`MX` 和 `NX` 按 X 的十字范围计数。逐格题保留格子右下角的组合标记，顶部只列已知规则，每条显示一次。

**选中与标灰。** 黄框标出选中的格子。选中任意线索时，蓝色标出线索本身及其范围。选中未开格时，绿色标出与它相关的已知线索。蓝绿重叠处显示为蓝绿色。三种颜色都用 50% 透明度覆盖在原有底色上，多选不会让颜色变深。已标雷和问号格不能单独触发高亮。线索的范围内没有待判断的格子时，线索变灰。问号始终用灰色粗体显示。

E 和 E' 从线索本身沿四个方向高亮连续的已知安全格。以 `7??.*` 为例，选中 7 只高亮 `7??`。第一个未开格会影响视距，选中它可反查这条线索。已标出的雷阻断视线。逐格规则按线索右下角的标记计算范围。

高亮只在本次图片中显示，不改变进度、不计参与。发送 `/min` 可再看普通棋盘。`/min A1 B2.` 会被拒绝，批量报安全格可写 `/min A1. B2.` 或 `/min A1 B2 .`。

**规则示例。** 每张图只讲一条规则。黄旗是雷，其余格都安全。每个小棋盘下方写有计算过程或错误原因。例如 E' 分别展示横箭头、竖箭头、相等时的 0 和指反方向的错误。组合规则可分开查，如 `/mines example Q/M`。示例用固定布局，不读取本群进度，不开局、不换题、不计参与。

**重复格子。** 跳过已翻开、已标雷的格子。同一条消息中同一格只看第一次，其他新格照常判定。提交的格子全部重复时，只回“提交的格子全部重复。”，不发图、不计参与。若有新格无法确定，按原消息中的序号和坐标指出。

**自动揭晓。** 开局、重置和整批提交通过后，自动翻开或标记单条线索就能确定的格子。新线索继续触发连锁，直到没有变化。例如 V 的 0 会翻开所有邻格，M 的 1 会翻开周围的灰格。N 的 0 可能表示黑灰雷数相等，此时不会把邻格全翻开。全盘剩余雷数为 0 或等于未知格数时自动补齐。需要联合多条线索的推理留给玩家。

开局只发送和保存自动揭晓停下来的棋盘。若整题自动解完，跳过这道题，在相同规则和尺寸下换题，不计参与或成绩。重置回到本题自动揭晓后的开局。查看已有棋盘、提示和提交失败不会触发自动揭晓。

**协作计分。** 翻开所有安全格时，本局成功提交过安全格或雷的每个玩家各加一题。只看棋盘、只用提示、被驳回或重复报别人已提交的格子都不算参与。使用提示后正常提交仍可得分。重置和放弃清空本局参与名单。每次通关独立计分，同一个人跨群重做也能分别累计。榜单统计有过有效提交的玩家，未通关时显示 0。

**超级管理员私聊。** `/mines` 列出各群的完整题目标识，例如 `[Q][M][@c]8x8-26-9314`，空闲群标注“未开局”。`/mines rank` 返回总榜。用 `/configuration`（`/config`、`/conf`）查看 Bot 当前加入的所有群和已加的所有好友的配置。名称用“群名（群号）”和“昵称（QQ 号）”，未配置项列出默认值。列表过长会分条发送。

**每步必须能由已知条件推出。** 每批坐标都按提交前的棋盘独立核验。即使与最终答案一致，只要仍存在其他可能，也算有误。出错时只回复第一处有误的序号和坐标，例如“第 2 格 A1 有误。”，不发图。整批提交失败或推理超过 8 秒时保留原局。

### 本机离线安装与验收

在 Ubuntu 的 AlgoQuest 项目目录执行以下命令。需要支持 C++23 的 g++、已有的 Python 虚拟环境和本地 MinesweeperAI 数据目录。数据目录应含 `game_data/puzzle/all_puzzles_dedup.txt`、`policies.json` 和 `puzzle_index.json`。仓库提供 [判定器源码](native/mines/minevar_judge.cpp)，题库、权重和生成的二进制文件由部署方提供或构建。

```bash
.venv/bin/python scripts/build_mines.py /path/to/MinesweeperAI
.venv/bin/python -m scripts.verify_mines
.venv/bin/python -m scripts.build_mines_examples --output /path/to/preview
.venv/bin/python -m pytest -q tests/test_mines.py tests/test_mines_examples.py tests/test_contact_reports.py
```

构建脚本生成 `build/mines/minevar_judge` 和只读索引 `build/mines/bank.sqlite3`。现有题库共 146,291 条记录，覆盖 179 个规则标签和 716 种规则与尺寸组合。模型仅对提示候选排序，C++ 求解器验证结论和反例。换题使用现有题库，不生成新题。更新源码、权重或题库后重新构建。

模式一览图缓存在 `mines/mode.png`，各群共用一张。单规则示例图在首次使用时生成，保留在运行数据目录的 `mines/examples/`，各群共用。可用 `scripts.build_mines_examples` 预先渲染全部示例并用本地判定器核验，加 `--output` 可另存 PNG 和离线预览页 `index.html`。示例未纳入群棋盘和榜单的清理流程。

运行数据目录下的 `mines/games.sqlite3` 保存当前进度、本局参与名单及每群每人的累计数。每群在 `mines/rendered/` 只保留一张当前棋盘，进度变化时覆盖，通关或放弃时移除。文件丢失可按存档重画。选中高亮、提示、通关图及扫雷榜单只用于当前回复。

## 命令、权限和缓存

正式命令与示例均使用完整英文名称：`/current`、`/ranklist`、`/initialize`、`/configuration`、`/delete`。保留至少三个字母的无歧义前缀，例如 `/cur`、`/sub`、`/giv`、`/ran`、`/ini`、`/conf`、`/cont`、`/del`；常用的 `/rank`、`/init`、`/config` 也继续可用。完整用法如 `/submit codeforces medium 完整思路`，简写为 `/sub cf med 完整思路`。

难度使用 `check-in / easy / medium / hard / impossible`，统一三字母缩写为 `chk / esy / med / hrd / imp`；题源仍兼容 `cf / at`。图中五档按 `IMP / HRD / MED / ESY / CHK` 排列。旧 `ci`、`mid` 和单字母难度不支持。

`/help` 按普通用户、群管理员和超级管理员分别展示当前可用命令。`/queue`（`/que`）仅超管私聊可用，显示当前 Bot 的练习与比赛判题队列，包括用户名（用户ID）、尝试题目、等待/准备判题/判题中/更新题目状态；比赛只显示比赛ID与正式字母，不暴露原题。完成、取消、异常退出后即移除队列元信息，不保存正文。

比赛 AC 在赛后最终结算时计入对应题源和难度的已通过统计；赛中不变化，DQ 不计入，WA 不增加过题数。每场每人每题只计一次，重复结算和崩溃重试不会重复加。启动时会补入历史已结算比赛的 AC；删除已结算比赛不扣除过题数。

只记录实际接收的提交，不记录普通 QQ 上下文。练习引用最多24小时、1000条，换题清理；比赛关闭新引用，提交正文在结算、DQ、删赛后清理，保留必要成绩。题面、题解文字、收藏和统计独立于图片缓存。

当前题和预备题各保留一份图片，不受过期时间和容量淘汰影响；通过或放弃换题后才随旧题清理。扫雷榜、练习榜和个人卡在内存生成，赛时查榜图和个人 Rating 变化图发完即释放。封榜和 Rating 变化总表每批共用一张图片，推送结束后释放，失败重试复用已冻结的内容。赛后最终总榜保存在 `contests/boards/`，不参与过期或容量淘汰。其他临时图片默认5分钟过期，每60秒扫描一次，原题参考配图最多保留1天。图片缓存合计默认256MiB，超限优先清理旧图，最近30秒生成或待上传的图片先保留。题面 PNG 删除后从语义正文恢复，不重复抓取或调用 AI。`source/` 原始图片、PDF题册、正文/公式资源和数据库不受图片清理影响。

```env
ALGOQUEST_IMAGE_CACHE_TTL_SECONDS=300
ALGOQUEST_IMAGE_CACHE_MAX_MB=256
```

## ChatGPT 订阅优先、DeepSeek 回退

详细操作见 [GPT订阅登录、试用、登出和换号](docs/GPT_LOGIN.md)。

翻译、日常判题、题解、无分题估值、比赛判题与搜索统一使用`gpt-6.3-astra`、`xhigh`。比赛默认直接GPT优先，GPT不可用再回退DeepSeek Flash；口胡标准与练习0.4/比赛0.3门槛保持。`GPT_ENABLED=true`时使用官方Codex app-server和ChatGPT订阅，额度至少保留10%，未登录、额度不足/未知、网络或返回错误时回退DeepSeek。不使用API账单或额外credits绕过保留额度。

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
GPT_QUOTA_LIMIT_ID=codex
GPT_QUOTA_TIMEOUT_SECONDS=15
GPT_TIMEOUT_SECONDS=600
GPT_MAX_OUTPUT_CHARS=200000
GPT_CODEX_COMMAND=
GPT_CODEX_AUTO_UPDATE=true
GPT_CODEX_HOME=.private/codex
GPT_HTTP_PROXY=
```

从项目根目录执行（Ubuntu/WSL）：

```bash
# 第一次没有Codex时安装；现有 .private/bin/codex 可以直接用
.venv/bin/python -m scripts.ai_setup install-codex
# 设备码登录：在浏览器打开终端给出的链接，输入一次性验证码
.venv/bin/python -m scripts.ai_setup login
.venv/bin/python -m scripts.ai_setup status
.venv/bin/python -m scripts.ai_setup quota
# 只发一次很短的GPT请求试用，会使用少量订阅额度
.venv/bin/python -m scripts.ai_setup test
# 登出Bot账号
.venv/bin/python -m scripts.ai_setup logout
# 登出后重新登录另一个账号
.venv/bin/python -m scripts.ai_setup switch-account
```

设备码登录需在 ChatGPT 安全设置或工作区权限中启用；不可用时使用 `login --browser` 或 `switch-account --browser`。若浏览器自动选择旧账号，用无痕窗口打开登录链接并登录目标账号。远程服务器使用设备码方式，在自己电脑的浏览器完成授权；同样从服务器项目目录执行上述命令。

`.private/codex` 是 Bot 独立的登录目录，以上命令不会退出你平常使用的 Codex 终端账号。每次请求使用独立临时会话，不读取项目或 QQ 历史。`quota` 只查额度，登录或换号后下一次请求生效。修改 `.env` 后需重启 Bot。

开启 GPT 后，Bot 默认在后台每 24 小时检查一次官方 npm 稳定版，重启沿用上次检查时间。只更新项目自带的 Codex 和原生搜索依赖的 `codex-code-mode-host`。下载包通过 SHA-512 校验、新程序能返回正确版本号之后才替换，失败时继续用旧版。检查不占订阅额度，每次判题或问答也不用等检查完成。需要固定版本时，在 `.env` 设置 `GPT_CODEX_AUTO_UPDATE=false`。

代理仅供GPT使用，不修改DeepSeek、抓题或系统代理。设置 `AI_PROXY_AUTOSTART=true` 后，`ai_setup` 的登录/换号/额度/试用/安装操作会自动启动或复用项目代理；登出和本地状态不依赖网络。Bot调用GPT前也会恢复代理。启动使用文件锁防止重复进程，只监听本机回环，不抢占或停止已有端口的进程。

```env
AI_PROXY_AUTOSTART=true
AI_PROXY_COMMAND=
AI_PROXY_NODE_FILE=.private/proxy/node.json
GPT_HTTP_PROXY=http://127.0.0.1:17898
```

代理二进制放在 `.private/bin/mihomo`（Windows为mihomo.exe），节点文件为单个Mihomo代理对象；运行配置、进程记录和日志都在 `.private/proxy/`。节点、账号、`.private/` 和 `.env` 都不进Git，普通同步也不上传 `.private/`。只有明确授权时才单独向服务器复制代理二进制和node.json；不复制 `.private/codex`。服务器使用自己的回环监听与独立GPT登录。参考[官方登录说明](https://learn.chatgpt.com/docs/auth)与[官方app-server文档](https://learn.chatgpt.com/docs/app-server)。

## DeepSeek AI 评审 / 中文翻译 / LaTeX 公式渲染 启用说明

### LaTeX 公式渲染
**始终启用，无需配置。** 每次刷新新题时自动将 Codeforces 题面中的数学公式渲染为精美数学符号。若用户看到的是旧的缓存题目，管理员重新 `/giveup` 或重启触发预热刷新即可。

### DeepSeek 提交评审

`/submit` 使用统一AI路由；`DEEPSEEK_API_KEY` 用作回退，未启用或未登录GPT时需要配置。题面翻译保留原题场景，只把人物称呼换成《白圣女与黑牧师》中的角色名；变量、编号、输入输出字面量和数学条件保持原意。

```env
DEEPSEEK_API_KEY=你的API Key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash
DEEPSEEK_TRANSLATION_ENABLED=true
DEEPSEEK_TIMEOUT_SECONDS=1800
DEEPSEEK_MAX_TOKENS=24000
DEEPSEEK_JUDGE_MAX_TOKENS=131072
ALGOQUEST_DATA_DIR=
AQ_RATING_CHECK_IN=0,1000
AQ_RATING_EASY=1000,1500
AQ_RATING_MEDIUM=1500,2100
AQ_RATING_HARD=2100,2700
AQ_RATING_IMPOSSIBLE=2700,inf
```

`ALGOQUEST_DATA_DIR` 默认留空即可，此时运行数据固定存放在项目根目录的 `data/` 下，不受 systemd `WorkingDirectory` 影响。只有当你想把榜单、群配置、题目缓存等运行数据单独放到别的磁盘时，才需要填写绝对路径，例如 `/var/lib/algoquest`。

判题使用 `deepseek-flash`（官方当前对应 V4.1 Flash）的高强度思考和 JSON 输出模式。翻译、判题和题解统一读取 `DEEPSEEK_MODEL`，默认 `deepseek-flash`；旧的分任务、分难度模型配置仍不生效。`DEEPSEEK_JUDGE_MAX_TOKENS` 是独立的推理加回答预算，默认 131072；被截断时预算翻倍重试一次，最多 393216，异常或空结果不会写入榜单。`DEEPSEEK_TIMEOUT_SECONDS` 默认 1800 秒。

**判题宽严度**：只评审题目特定的关键观察，以及一条能得到正确答案的大致实现路径。不要求样例模拟、测试数据、证明或证明轮廓，也不要求完整状态转移、边界、下标和数据结构实现。复杂度最好给出量级，未写时可按路径合理估算，不能因没写复杂度而单独拒绝。score 衡量观察/路径的可行程度，confidence 衡量对该判断的把握，都不按讲解详细程度打分。练习门槛为 score/confidence 均至少 **0.4**，比赛均至少 **0.3**。只有关键词、需另发明关键算法才能补全、明确核心错误或明显超限时仍不通过。checks 整体缺失记 UNCERTAIN；旧 samples/extra_tests/proof 字段不再作为拒绝门槛，也不再要求模型生成。AI 思路评审不会编译运行程序。

修改 `.env` 后需要重启 bot 服务。`.env` 不随 Git 提交；服务器使用自己的 `.env`，更新源码不会自动覆盖服务器密钥或本地配置。

`#sl` 状态查询仅限全局超级管理员。本项目不会在 `/help` 或其他自动提示中公布该入口。必须先在 SnowLuma WebUI 的 OneBot 配置中关闭其原生状态命令；若直接编辑 SnowLuma 当前账号生效的 `config/onebot.json`，将 `statusCommand.enabled` 设为 `false` 后重启 SnowLuma。SnowLuma 原生命令在转发事件到 NoneBot 之前就会回复，单靠本项目无法限制它。关闭原生命令后，本项目会处理 `#sl`：超管看到 SnowLuma 在线状态和运行秒数，普通成员静默。

### 洛谷参考题解与图片输出

在本地 `.env` 中配置 `LUOGU_COOKIE` 后，CF 和 AtCoder 判题、题解生成都会补充洛谷社区题解。CF 题号映射为 `CF1A`，AtCoder 保留完整任务 ID，例如 `AT_arc017_1`。
题解列表固定使用 `?orderBy=time`，按分页数量读取最后一页并选最后一篇；若列表仅提供摘要，会继续读取原文章全文。参考内容以题面为准，不要求用户采用与参考相同的算法。

```env
LUOGU_SOLUTIONS_ENABLED=true
LUOGU_COOKIE=
LUOGU_SOLUTION_CACHE_TTL_SECONDS=604800
TUTORIAL_IMAGE_TIMEOUT_SECONDS=30
```

Cookie 仅保存在不入 Git 的 `.env` 中，不会写入题解缓存或发送给图片站点。首次读取成功后，文字缓存到 `data/tutorials/luogu/`；默认七天内复用。登录失效、网络错误时使用已有缓存或官方题解，不阻断判题；无 Cookie 时不请求登录题解页。失败后等待五分钟再尝试。

放弃当前题、提交通过和管理员强制通过时，均发送支持 LaTeX、Markdown 的题解图片。参考配图下载到 `data/tutorials/images/`，以 data URI 嵌入图片，不依赖用户打开外链。生成题解中引用的配图保持段落位置；未引用的参考图片附在“参考题解配图”部分。最终 PNG 缓存于 `data/solutions/`。图片暂时不可下载时显示占位，下次会重试；渲染失败时回退文字。

数学渲染首次下载固定版本 MathJax 完整 SVG 资源到 `data/render_assets/`，之后本地加载，无需每次访问 CDN 或下载数学字体。首次下载有三个镜像可回退；公式未渲染完成时不缓存含原始 LaTeX 的 PNG。

新题自动使用最新翻译规则。调整提示词不会清空当前题、预备题或正文缓存；已有题继续使用，之后新生成的译文采用新风格。更新配置和源码后需要重启 Bot。

### 个性化文案配置

发布版默认使用 `AlgoQuest` 作为机器人英文名。品牌名和榜单文案可以放在 `.env` 中配置，避免改源码；`/help` 会根据当前群配置自动生成，不再通过 `.env` 覆盖：

```env
NICKNAME=["AlgoQuest","算法练习"]
ALGOQUEST_DISPLAY_NAME=AlgoQuest
ALGOQUEST_RANKLIST_TITLE="{app_name} AQ Ranklist"
ALGOQUEST_RANKLIST_SUBTITLE=""
ALGOQUEST_RANKLIST_FOOTER="Same AQ Rating and solved vector share rank."
ALGOQUEST_USER_RANK_TITLE="{user_name}'s {app_name} Card"
```

排行榜先按个人 AQ Rating 降序；同分时按 `impossible -> hard -> medium -> easy -> check-in` 的过题数向量降序，分数与向量都相同时并列。五档通过数为 CF 与 AtCoder 练习的合计，图片同时显示整数 AQ Rating 与过题数。个人初始分默认500，练习只记过题数，比赛才结算Rating。启动时会自动修复旧版练习数据，把已有 `source_solved_counts` 重新汇总到总通过数。

用法：

```text
/submit codeforces easy 我的做法是先排序，然后用双指针维护……
```

补充思路时，可以引用自己上一条提交，再发：

```text
/submit codeforces easy 这里补一下为什么这样选是对的……
```

引用的提交还引用了更早的提交时，会一起带上，按从旧到新排列；后面的内容明确修正前文时，以修正为准。也可以引用后只发 `/submit codeforces easy`，重新提交已有内容。只能引用当前群/私聊中、自己对当前这道题的提交，按实际题目及出题轮次核对；其他人、其他题目、普通聊天或没有记录的旧消息都无效。无效引用会说明原因，有新内容时只判新内容，没有新内容则不判题。

引用记录只从新版本实际收到的 `/submit` 建立，不读取整段聊天，也不递归请求 QQ 历史消息。每条只存这次新写的文本、父提交消息 ID，以及核验作者和题目所需的信息，不重复保存整条引用链。保存位置为 `data/submissions/references.sqlite3`（支持 `ALGOQUEST_DATA_DIR`），换题时立即清理旧轮次记录，后台每分钟清理一次，最多保留 24 小时、1000 条。重启后仍可使用未过期的记录；断链或记录已清理时会提示，不会悄悄把残缺的链交给判题。每条链含本次提交最多 20 条，合并后的文本最多 48000 字符；超限需要整理成一条再交，不会静默截断。清理引用不影响解题统计。

判题只发一条接收/排队提示和一条结果，引用情况合并在接收提示里；结果保留通过情况、提交次数和具体问题，去掉重复总结、置信度及固定的“复杂度已检查”等文案。

评审结果会写入：

```text
data/submissions/users.json
```

练习判题不计算个人 Rating：`/submit` 和 `/pass` 只累计提交和解题数。通过时回复 `过了，这题cf rating 2800，AQ rating 2650。`，放弃时同样列出原站和 AQ 两套题目难度；AT 题显示 `at rating`（AtCoder Problems difficulty）。原站未提供时显示“暂无”，不会拿 AQ 分数代填。原站分数仅用于展示，AQ 分组、Perf 和比赛积分都不依赖它。榜单和题解图片不显示个人积分。

首次运行新版本时，会自动迁移 `submissions/users.json`，删除旧的积分、涨分和历史积分字段，保留解题数与提交次数。旧榜单、题解 PNG 会清理并按新样式重新生成；当前题面、题库、题解配图、收藏、群/私聊配置不受影响。迁移标记在 `data/practice_schema.json`，迁移不会每次启动都清空图片缓存。

### 题目难度区间配置

CF 与 AtCoder 共用 AQ 自有难度刻度。五档区间从 `.env` 的 `AQ_RATING_*` 读取，格式是 `min,max`，区间左闭右开 `[min, max)`，最后一档可写 `inf`。旧 `CF_RATING_*` 和 `AT_RATING_*` 已不再参与分组：

```env
AQ_RATING_CHECK_IN=0,1000
AQ_RATING_EASY=1000,1500
AQ_RATING_MEDIUM=1500,2100
AQ_RATING_HARD=2100,2700
AQ_RATING_IMPOSSIBLE=2700,inf
```

### DeepSeek 中文翻译
在 `.env` 中配置以下三项后重启 bot：

```env
DEEPSEEK_API_KEY=你的API Key      # 必填
DEEPSEEK_BASE_URL=https://api.deepseek.com   # 默认值，可改
DEEPSEEK_TRANSLATION_ENABLED=true # 设为 true 启用题面中文翻译
```

- `DEEPSEEK_TRANSLATION_ENABLED=false` → 使用英文原始题面
- `DEEPSEEK_TRANSLATION_ENABLED=true` → 翻译成简体中文，保留原题背景与本意，只替换人物名
- 旧变量 `DEEPSEEK_OBFUSCATION=true` 仍兼容为“启用翻译”；不会改编原题场景
- API 调用失败时自动回退为原始题面，不影响 `/giveup` 正常使用
- DeepSeek 翻译、题解及练习判题共用异步锁，比赛判题另有并发上限。
- 翻译、判题和题解在全部难度下使用 `.env` 中的 DeepSeek 模型，默认 `deepseek-flash`。旧版 `.env` 中的分任务、分难度模型变量已不再参与选模；部署时可删除这些旧行。
- `DEEPSEEK_BASE_URL` 留空时自动使用 `https://api.deepseek.com`；填写自定义地址时必须包含 `http://` 或 `https://`，且只填写 API 根地址，不要追加 `/chat/completions`。

CF 和 AtCoder 共用“题目描述 → 输入格式 → 输出格式 → 数据范围 → 说明”的章节顺序；没有的内容不补写。术语统一，明确保留连续性、严格性、操作顺序与跨测试用例总和限制。具体人物换成塞西莉亚、劳伦斯等角色，同一人物前后一致；编号群体不逐个起名，输入输出中的名字等字面量也不能改。

`source/translation_examples.json` 保存四组经校对的原文/译文：CF4A、CF580A、AtCoder abc294_d、abc237_d。由6.1 Sol medium生成，两站和GPT/DeepSeek回退共用这四组示例。示例只供参考风格，不得把其中的条件、人物或数值带入当前题；旧缓存不会因此清空或换题。

### 题库抓取与缓存

Codeforces 和 AtCoder 随机题缓存完全分开：

```text
data/codeforces/problemset.json
data/codeforces/states/
data/codeforces/rendered/
data/atcoder/problemset.json
data/atcoder/states/
data/atcoder/rendered/
data/render_cache_version.json
```

启动时 bot 会先检查现有 `cur_state` 和 `next_state`。如果两个槽位都有有效图片且渲染版本未过期，就直接复用，不会重新随机和渲染；只有缺少题目、图片文件丢失或渲染版本变化时才补题。

每次修改题面渲染机制后，需要在代码中递增 `bot/services/problem_random.py` 里的 `RENDER_VERSION`。下次启动时会自动清空 `states/` 和 `rendered/` 缓存，再重新补齐题目；题库 API 缓存 `problemset.json` 会保留。

AtCoder 题库元数据来自 AtCoder Problems API：

```text
https://kenkoooo.com/atcoder/resources/merged-problems.json
https://kenkoooo.com/atcoder/resources/problem-models.json
```

AtCoder 随机池只保留常规比赛题目，当前 contest id 需要匹配 `abc`、`arc`、`agc` 或 `atc` 前缀；`typical90`、`practice2` 等专题/练习合集不会进入随机。

相关可调参数：

```env
CODEFORCES_HTTP_TIMEOUT_SECONDS=60
ATCODER_HTTP_TIMEOUT_SECONDS=60
TUTORIAL_TIMEOUT_SECONDS=900
TUTORIAL_FETCH_ATTEMPTS=5
PROBLEM_FETCH_RETRY_DELAY_SECONDS=5
PROBLEMSET_FETCH_RETRY_DELAY_SECONDS=10
PROBLEM_FETCH_MAX_ROUNDS=0
PROBLEM_STARTUP_FETCH_MAX_ROUNDS=1
PROBLEM_BUFFER_MAINTENANCE_INTERVAL_SECONDS=60
ATCODER_API_REQUEST_INTERVAL_SECONDS=1.1
CODEFORCES_PROBLEM_PAGE_BASES=https://codeforces.com/problemset/problem,https://mirror.codeforces.com/problemset/problem
CODEFORCES_CONTEST_PAGE_BASES=https://codeforces.com/contest,https://mirror.codeforces.com/contest
CODEFORCES_CLOUDSCRAPER_ENABLED=true
LUOGU_ENABLED=true
LUOGU_HTTP_TIMEOUT_SECONDS=30
VJUDGE_ENABLED=false
VJUDGE_HTTP_TIMEOUT_SECONDS=60
PROBLEM_HTTP_PROXY=
```

- `PROBLEM_FETCH_MAX_ROUNDS=0` 表示题面抓取/渲染失败后持续重试，直到抓到可用题目。
- `PROBLEM_STARTUP_FETCH_MAX_ROUNDS=1` 表示启动时每档最多试一轮，避免 CF 主站/镜像不可用时卡住启动；启动后后台维护任务会继续补题。
- `PROBLEM_BUFFER_MAINTENANCE_INTERVAL_SECONDS` 控制后台补题间隔。只有题目槽位或题面正文缺失时，后台才会补题；仅 PNG 过期时用已有正文重新渲染，不抓题或调用 AI。
- 后台维护只会补充缺失或损坏的题面缓存。简要题解 `ai_brief` 属于可选数据，生成失败不会删除题面、换题或在每轮维护中重复调用 DeepSeek，以免配置错误时持续消耗 API 额度。
- `CODEFORCES_CLOUDSCRAPER_ENABLED=true` 表示普通 httpx 抓取 CF 题面失败后，再尝试使用 `cloudscraper` 处理 Cloudflare challenge。它不是万能的；如果 CF 的 challenge 需要真实浏览器交互或当前服务器 IP 被强拦，仍然需要代理或可用镜像。
- `LUOGU_ENABLED=true` 表示 CF/AtCoder 主站题面抓取失败后，尝试解析洛谷搬运页。CF 的回退顺序为主站/镜像/cloudscraper -> 洛谷 -> VJudge，AtCoder 为主站 -> 洛谷。洛谷题面页是公开页面，不需要账号或 Cookie。
- `LUOGU_HTTP_TIMEOUT_SECONDS` 控制单次洛谷题面请求超时。洛谷可能尚未搬运新题；页面不存在、数据为空或解析失败时，该候选会被跳过，随机池自动换一道题继续抓取。
- 洛谷仅作为题面、样例和时空限制的备用来源，不强制抓取洛谷题解。Codeforces 官方 tutorial 获取失败时会直接忽略，不阻塞出题与渲染。
- `VJUDGE_ENABLED=true` 表示 CF 主站、镜像站、cloudscraper 和洛谷都抓取失败后，再用 VJudge 登录态抓取题面描述。VJudge 只作为 Codeforces 题面的最后兜底，不影响 AtCoder 随机池。
- `VJUDGE_HTTP_TIMEOUT_SECONDS` 控制访问 VJudge 页面和题面描述接口的超时时间。
- `PROBLEM_HTTP_PROXY` 只代理 CF、VJudge、洛谷、AtCoder 题库 API、题面和题解抓取，不影响 DeepSeek、SnowLuma、OneBot 或系统中的其他程序。使用 Clash/Mihomo 时通常填写 `http://127.0.0.1:7890`。
- `PROBLEMSET_FETCH_RETRY_DELAY_SECONDS` 控制 CF/AT 题库 API 失败后的重试间隔。
- `ATCODER_API_REQUEST_INTERVAL_SECONDS` 控制连续访问 AtCoder Problems API 的间隔，默认大于 1 秒。

### 使用 Clash/Mihomo 的 Trojan 代理抓取题目

Bot 不能直接把 `trojan://...` 当作 HTTP 代理。正确链路是：

```text
AlgoQuest -> http://127.0.0.1:7890 -> Clash/Mihomo -> Trojan 节点或直连 -> 题目来源站
```

这里推荐服务器使用 Mihomo（Clash.Meta 内核）。代理端口只监听本机回环地址，不要把 `7890` 暴露到公网，也不需要开启 TUN 或全局系统代理。

#### 1. 安装 Mihomo

从官方 Releases 下载与服务器架构匹配的 Linux 版本：

```text
https://github.com/MetaCubeX/mihomo/releases
```

先确认服务器架构：

```bash
uname -m
```

- `x86_64`：选择 `linux-amd64`。
- `aarch64` / `arm64`：选择 `linux-arm64`。

解压后把二进制安装到固定位置。假设解压得到的文件名是 `mihomo`：

```bash
chmod +x mihomo
sudo install -m 755 mihomo /usr/local/bin/mihomo
/usr/local/bin/mihomo -v
```

创建专用用户和目录：

```bash
sudo useradd --system --home-dir /var/lib/mihomo --create-home --shell /usr/sbin/nologin mihomo
sudo install -d -m 750 -o mihomo -g mihomo /etc/mihomo /var/lib/mihomo
```

如果提示 `user 'mihomo' already exists`，可以忽略并继续。

#### 2. 放入 Clash 配置

如果代理服务商提供“Clash 订阅”或可下载的 Clash YAML，优先使用它，不要把订阅 URL、Trojan 密码或完整配置提交到 Git 仓库。将配置保存为：

```text
/etc/mihomo/configuration.yaml
```

然后确认配置中至少有下面几项；已有同名项时修改原项，不要重复添加：

```yaml
mixed-port: 7890
allow-lan: false
bind-address: 127.0.0.1
mode: rule
log-level: info
```

如果服务商只提供单条 Trojan 节点信息，可以按其给出的服务器、端口、密码、SNI 和传输方式填写。最基础的 TCP Trojan 示例是：

```yaml
mixed-port: 7890
allow-lan: false
bind-address: 127.0.0.1
mode: rule
log-level: info

proxies:
  - name: algoquest-trojan
    type: trojan
    server: 代理服务器域名
    port: 443
    password: "Trojan 密码"
    sni: TLS 证书对应域名
    client-fingerprint: chrome
    udp: true

proxy-groups:
  - name: ALGOQUEST-PROXY
    type: select
    proxies:
      - algoquest-trojan

rules:
  - DOMAIN-SUFFIX,codeforces.com,ALGOQUEST-PROXY
  - DOMAIN-SUFFIX,vjudge.net,ALGOQUEST-PROXY
  - DOMAIN-SUFFIX,atcoder.jp,ALGOQUEST-PROXY
  - DOMAIN-SUFFIX,kenkoooo.com,ALGOQUEST-PROXY
  - DOMAIN-SUFFIX,luogu.com.cn,DIRECT
  - MATCH,DIRECT
```

如果节点使用 WebSocket、gRPC 或 Reality，不能直接套用这个基础示例，应该使用服务商生成的 Clash 配置，因为这些节点还需要额外的传输参数。

限制配置文件权限并检查语法：

```bash
sudo chown mihomo:mihomo /etc/mihomo/configuration.yaml
sudo chmod 600 /etc/mihomo/configuration.yaml
sudo -u mihomo /usr/local/bin/mihomo -t -d /var/lib/mihomo -f /etc/mihomo/configuration.yaml
```

#### 3. 使用 systemd 托管 Mihomo

创建服务：

```bash
sudo nano /etc/systemd/system/mihomo.service
```

写入：

```ini
[Unit]
Description=Mihomo Local Proxy
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=mihomo
Group=mihomo
WorkingDirectory=/var/lib/mihomo
ExecStart=/usr/local/bin/mihomo -d /var/lib/mihomo -f /etc/mihomo/configuration.yaml
Restart=on-failure
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

启用并查看日志：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mihomo
sudo systemctl status mihomo --no-pager
sudo journalctl -u mihomo -f
```

确认本地代理端口已经监听：

```bash
sudo ss -lntp | grep ':7890'
```

#### 4. 先独立测试代理

检查代理出口是否工作：

```bash
curl -x http://127.0.0.1:7890 -I -L --max-time 30 https://codeforces.com/
curl -x http://127.0.0.1:7890 -I -L --max-time 30 https://vjudge.net/
```

再测试实际 CF 题面：

```bash
curl -x http://127.0.0.1:7890 -sS -L --max-time 30 \
  -o /dev/null -w 'HTTP %{http_code}, total %{time_total}s\n' \
  'https://codeforces.com/problemset/problem/685/E?locale=en'
```

理想结果是 `HTTP 200`。如果仍然是 `403` 且响应头包含 `cf-mitigated: challenge`，说明该代理节点的出口 IP 也被 Cloudflare 验证；在代理服务中换节点后重新测试。

#### 5. 让 AlgoQuest 只对题库使用代理

修改项目 `.env`：

```env
PROBLEM_HTTP_PROXY=http://127.0.0.1:7890
CODEFORCES_PROBLEM_PAGE_BASES=https://codeforces.com/problemset/problem
CODEFORCES_CONTEST_PAGE_BASES=https://codeforces.com/contest
VJUDGE_ENABLED=true
LUOGU_ENABLED=true
```

启用代理后先只保留 CF 主站，避免当前不可达的 `mirror.codeforces.com` 为每次失败额外增加一次完整超时。洛谷通常可从中国大陆服务器直连，因此上面的 Mihomo 规则让它走 `DIRECT`；洛谷失败后 VJudge 仍作为 CF 的最后兜底。

重启并观察日志：

```bash
sudo systemctl restart algorithmic-bot.service
sudo journalctl -u algorithmic-bot.service -f
```

如果实际服务名是 `algoquest.service`，把上面的 `algorithmic-bot.service` 换成 `algoquest.service`。

注意：`cf_clearance` 等 Cloudflare Cookie 通常与浏览器指纹和出口 IP 有关。切换到代理后旧 Cookie 可能失效；如果代理能直接返回题面就不需要 Cookie，否则需要让浏览器使用同一个代理节点重新通过验证，再导出新 Cookie。不要把代理订阅、Trojan 密码或 Cookie 发到公开聊天、写进 README 或提交到 Git。

### CF / AtCoder 登录 Cookie 详细说明

如果服务器抓 CF 题面时日志里出现 `Cloudflare challenge`、`403`、`503`，通常不是 bot 渲染坏了，而是服务器访问 CF 主站或镜像站被拦。可以让 bot 带上你登录后的 Cookie 去访问主站。

方式一：导出 `cookies.txt`

1. 在浏览器里登录 Codeforces 和 AtCoder。
2. 安装浏览器扩展 `Get cookies.txt LOCALLY` 或类似 Cookie 导出工具。
3. 分别打开 `https://codeforces.com` 和 `https://atcoder.jp`，导出 Netscape 格式的 `cookies.txt`。
4. 上传到服务器，例如：

```bash
mkdir -p /home/AlgoQuest/secrets
scp codeforces-cookies.txt root@你的服务器:/home/AlgoQuest/secrets/codeforces-cookies.txt
scp atcoder-cookies.txt root@你的服务器:/home/AlgoQuest/secrets/atcoder-cookies.txt
```

5. 在服务器项目目录的 `.env` 里填写：

```env
CODEFORCES_COOKIES_FILE=/home/AlgoQuest/secrets/codeforces-cookies.txt
ATCODER_COOKIES_FILE=/home/AlgoQuest/secrets/atcoder-cookies.txt
VJUDGE_COOKIES_FILE=/home/AlgoQuest/secrets/vjudge-cookies.txt
CODEFORCES_USER_AGENT=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36
ATCODER_USER_AGENT=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36
VJUDGE_USER_AGENT=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36
```

方式二：Edge 不装插件，直接复制 Cookie 请求头

1. 用 Edge 登录 `https://codeforces.com`。
2. 按 `F12` 打开开发者工具，点 `网络` / `Network`。
3. 刷新页面。
4. 在请求列表里点第一条 `codeforces.com` 的文档请求。
5. 右侧点 `标头` / `Headers`。
6. 找到 `请求标头` / `Request Headers` 里的 `Cookie`。
7. 复制 `Cookie:` 后面的整行内容，填入 `.env`：

```env
CODEFORCES_COOKIE=JSESSIONID=xxx; 39ce7=xxx; cf_clearance=xxx
ATCODER_COOKIE=REVEL_SESSION=xxx
VJUDGE_COOKIE=JSESSIONID=xxx; JSESSlONID=xxx; cf_clearance=xxx
VJUDGE_USER_AGENT=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0
VJUDGE_ENABLED=true
```

AtCoder 同理，打开 `https://atcoder.jp` 后复制请求里的 `Cookie`，填到 `ATCODER_COOKIE`。

VJudge 同理，登录 `https://vjudge.net` 后复制文档请求里的 `Cookie`，填到 `VJUDGE_COOKIE`；再复制同一个请求的 `User-Agent`，填到 `VJUDGE_USER_AGENT`。VJudge 登录态会过期，过期后日志通常会出现“没有 dataJson”或跳转到登录页，此时重新复制 Cookie 即可。

重启 bot：

```bash
sudo systemctl restart algorithmic-bot.service
```

验证 Cookie 是否有效：

```bash
curl -I -L \
  -A "$CODEFORCES_USER_AGENT" \
  -b /home/AlgoQuest/secrets/codeforces-cookies.txt \
  "https://codeforces.com/problemset/problem/685/E?locale=en"
```

如果还是 `403` 且响应头里有 `cf-mitigated: challenge`，说明当前服务器 IP 仍被 Cloudflare 拦截。此时仅有登录 Cookie 不够，需要在服务器上配置能访问 CF 的代理，或者换一个可用的 CF 题面镜像，并把镜像填到 `CODEFORCES_PROBLEM_PAGE_BASES` / `CODEFORCES_CONTEST_PAGE_BASES`。

验证 VJudge Cookie 是否有效：

```bash
curl -I -L \
  -A "$VJUDGE_USER_AGENT" \
  -H "Cookie: $VJUDGE_COOKIE" \
  "https://vjudge.net/problem/CodeForces-685E"
```

如果返回登录页或 bot 日志提示 VJudge 页面没有 `dataJson`，说明 Cookie 无效、过期或复制不完整。VJudge 当前不能直接当作无登录公开代理使用；未登录访问 `https://vjudge.net/problem/CodeForces-685E` 会跳转到登录页，`/origin` 也会回到 Codeforces 原题页并继续遇到 Cloudflare challenge。

题面备用来源说明：

- CF 题面抓取顺序为：Codeforces 主站/镜像、contest 页面、cloudscraper、洛谷公开题面、VJudge 登录态题面接口。
- AtCoder 题面抓取顺序为：AtCoder 主站、洛谷公开题面。
- 洛谷题面无需登录。直接访问 `https://www.luogu.com.cn/problem/CF1603D` 即可得到公开题目 JSON；洛谷题解页可能要求登录，但 AlgoQuest 不依赖洛谷题解，因此不用配置洛谷账号或 Cookie。
- 洛谷尚未搬运某道题时，bot 会跳过该随机候选并继续抽取下一题，不会把不存在的页面写入缓存。
- VJudge fallback 会把 VJudge 的分段题面 JSON 转成现有 CF 渲染器使用的 `.problem-statement`，并从 VJudge 页面读取时间限制、空间限制和 editorial 链接。

## AQ 难度与比赛建立

AQ 是本项目自己的整数刻度，CF rating / AT difficulty 通过固定映射得到题目 AQ 难度。玩家初始 Rating 默认 500，可用 `AQ_INITIAL_RATING` 修改；题目 AQ 难度、个人 Rating 和单场 Perf 分别保存。

题目难度采用固定的单调分段映射，CF rating / AT difficulty 只负责确定 AQ 初值，比赛结果不再修正题目难度。同题源的相同原站分数始终得到相同整数 AQ 分数，不会逐题随机让 AI 打分。

默认锚点在 `source/aq_rating_mapping.json`。它由现有内容评估样本做单调拟合得到，是本项目约定的起始刻度，不代表官方跨站能力等价。`source/aq_difficulty_seeds.json` 保留评估依据；其中有原站分数的题也统一服从映射，个别评估不覆盖公式。仅无原站分数的题允许独立内容估值并缓存。

相邻锚点为 `(r0,a0)`、`(r1,a1)` 时，计算 `AQ = round(a0 + (r-r0)*(a1-a0)/(r1-r0))`；超出端点按最近线段外推，最终限制在 0–5000。可以在 `.env` 中替换锚点，原站分数严格递增，AQ 分数非递减；留空沿用文件中的默认值：

```env
AQ_RATING_CF_ANCHORS=
AQ_RATING_AT_ANCHORS=
# 自定义格式示例（仅说明语法）：AQ_RATING_CF_ANCHORS='[[0,0],[1000,700],[2000,1700],[4000,4000]]'
```

两站统一按 AQ 分组：签到 `[0,1000)`、简单 `[1000,1500)`、中等 `[1500,2100)`、困难 `[2100,2700)`、地狱 `[2700,inf)`，仍可通过 `AQ_RATING_*` 修改。原站分数存在的题直接映射进入题池，不需逐题调用 AI。

每场比赛保留选题当时的 AQ 难度快照，用这套快照计算所有人的 Perf；比赛结果只影响选手个人 Rating。调整映射需要重启，正在进行的比赛不追溯改分。无分题内容估值缓存于 `data/aq_rating/ratings.sqlite3`，比赛和个人 Rating 存于 `data/contests/contests.sqlite3`，与练习统计分开。

比赛服务包含建赛、定时通知、PDF、私聊提交、ACM榜、封榜滚榜和Perf为主的Rating结算。自动化验证使用临时数据库与模拟QQ接口；群文件API的实际支持仍需在部署后的SnowLuma中验证，不向真实联系人发送测试消息。

超管在私聊中建立比赛：

```text
/contest name:蓝毛杯#0 times:YYYY/MM/DD,HH:MM duration:60 penalty:5 difficulty:[1,1,1,1,1] frozen:15
/contest help
```

把日期替换为将来的北京时间。默认时长 60 分钟、错误罚时 5 分钟，`duration` 和 `penalty` 可省略。五个数字依次是签到、简单、中等、困难、地狱的题数，总题数为 1–52。CF/AT 在符合 AQ 区间的来源中随机混选，不接受 `source:` 参数。同名未删除比赛不能重复建立，答题时间区间不能与同Bot的其他比赛重叠，生成 ID 如 `C000001`。相邻比赛可以前一场截止后立即开始；无ID提交只绑定当前答题时段，上一场赛后滚榜不会接收新提交。

建赛后后台选题、准备题面与参考内容，再给创建者发纯文字管理员题单：`1. 题号 链接 难度 AQ 分数`，按 AQ 难度升序，不渲染管理员图片。题面准备可能耗时；失败保留记录。

```text
/contest C000001
/contest + CF1A
/contest - ARC_001B
/contest retry C000001
/contest delete C000001
```

查看比赛会选中它，`+/-` 修改当前选中的比赛。支持实际题号和旧 AT 字母别名。已有题目顺序不重排，管理员视图仍按难度显示；开赛时另生成、持久化一次统一的正式随机顺序，再发给创建者，开赛后禁止修改。删除会取消比赛，不执行结算。命令仅允许超管私聊操作。

`/contest help` 的配置示例可在 `.env` 中替换：

```env
ALGOQUEST_CONTEST_HELP_EXAMPLE="/contest name:蓝毛杯#0 times:YYYY/MM/DD,HH:MM duration:60 penalty:5 difficulty:[1,1,1,1,1] frozen:15"
```

### 赛程、题面和提交

`/contest list` 按开始时间升序列出接下来的比赛，私聊和开启 `algo:enable` 的群均可查询，不提前泄露题号。

比赛建立时、开赛前 1 天/1 小时/5 分钟向 Bot 加入的所有 `algo:enable` 群通知。在线时每 0.5 秒检查时间并触发，发送记录持久化；创建之前的提醒不补发，掉线错过超过一分钟的倒计时也不补发。群通知、PDF上传、组题和判题分开运行，PDF失败不阻塞封榜或滚榜。

开赛时固定一次随机题目顺序，统一编号 `A`–`Z`、`a`–`z`（区分大小写），并再次私聊创建者发送正式题单。群里收到开赛通知，整合PDF由匿名正文、样例、公式和插图一次排版为可选中文本的A4文档，浏览器直接分页，上传到群文件的 `contest` 子文件夹，显示文件名为“比赛名称.pdf”。部署时 Bot 与 SnowLuma 应能访问同一份本机PDF路径；桥接需要支持群文件列表、建文件夹和上传API。失败按下文的群发送配置重试并通知创建者，选手仍可私聊看题。

```text
/current A
/submit A 关键观察、大致实现路径，最好带复杂度
/ranklist C000001
/ranklist C000001
/rating
```

比赛命令在私聊中直接可用，不需先 `/initialize`，也不需提前报名。私聊收到一条有效提交即参赛，最终 0 AC 也纳入榜单和Rating；只看题、空提交、预报名不算参赛。保留 `/current C000001 A`、`/submit C000001 A 思路` 以及旧的 `/contest problem/submit C000001 序号 ...` 兼容写法。`/ranklist`、`/ranklist` 的比赛榜必须指定 ID；不带参数的 `/ranklist` 显示AQ排行榜。

每条提交按服务端收到命令的时刻计时，截止时刻本身不接收，排队或渲染耗时不计入。比赛不支持引用提交，也不读取被引用消息；每次提交需直接写完整思路，最多48000字符。练习提交仍支持自己的同题链式引用。同一人某题AC后，取消该题后续排队或在判的提交，不再调用AI、发判定或计WA；其他人和其他题不受影响。比赛判题比练习宽松，只私聊返回 `AC`、`未通过`、`暂未判定`，不给排队提示、错误位置、反例或题解。

比赛期间在任意群发送有效的比赛 `/submit`，会 **@该用户提醒**；同一场累计第二次群内提交即DQ，跨群累计，重复上报的同一消息不重复计数。DQ用户移出该场榜单与Rating，禁止继续提交，其未完成判题也不阻塞其他人结算。普通聊天、无效题目标号、非比赛时间不作为作弊提交。

管理员私聊 `/contest delete C000001` 删除比赛（`delete` 也可以）：停止组题、判题、PDF和滚榜任务，清空提交正文，给启用algo的群发送取消通知；未结算的不再加分，已结算的Rating保留。删除后赛程和榜单不再显示这场比赛，原比赛名、对外比赛ID和时间段可以重新使用，已上传的比赛PDF也会清理。取消通知与重试进度会保存，重启不会丢。

同一Bot的上一场结束到下一场开始必须至少间隔30分钟，刚好30分钟允许。这里按正式答题时间检查；滚榜、结算是否能在间隔内完成由管理员安排，不自动推迟下场开赛。

群文字通知和PDF分别计失败次数，默认失败后等30秒再试，连续3次失败就暂停该群的本场发送，并私聊创建者；其他群继续滚榜和结算。暂停不取消任何选手资格，也不会把未发送的消息标记为已送达。超管可私聊：

```text
/contest skip-group C000001 群号
/contest resume-group C000001 群号
```

恢复后从当前进度继续，不补播已经滚过的内容；若已滚榜完成，会发送尚未收到的最终榜、原题和Rating，不再发送开始封榜提示。题目准备失败时改发失败通知并停止倒计时，重试成功后恢复提醒。

`.env` 和 `.env.example` 中对应配置：

```env
CONTEST_GROUP_FAILURE_LIMIT=3
CONTEST_GROUP_RETRY_SECONDS=30
CONTEST_GROUP_API_TIMEOUT_SECONDS=10
```

### ACM榜、封榜和滚榜

`frozen` 表示最后多少分钟封榜，不填默认15分钟（短于15分钟的比赛取自身时长），`frozen:0` 关闭。`/ranklist C000001`、`/ranklist C000001` 可在算法群或私聊查看比赛图片榜，不受练习榜的 `rank:self` 限制。

排名按AC题数降序、总罚时升序，相同成绩共享名次。AC时间取从开赛起的整分钟数，题目罚时为首次AC分钟数加此前明确未通过次数乘 `penalty`。未AC的题罚时为0，失败100次与0次对Perf没有区别；榜单仍可显示尝试次数。接口故障/不确定不算WA；会影响首次AC或罚时的未决提交会阻止赛后揭晓与结算，可由超管结束后 `/contest rejudge C000001` 重判。

比赛榜和Rating结算以图片发送；封榜开始自动往各算法群发送冻结榜，截止线后的提交只显示 `?N`，不泄露AC/WA；封榜前收到、尚未判完的提交仍可更新其公开结果。符号 `+N/T` 表示T分钟AC、此前N次未通过（没有失败时显示+0），`-N` 表示N次未通过，`?N` 表示待判/待揭晓。

结束并完成有效判题后，从当前可见榜尾逐步揭晓有隐藏提交的选手，每次揭晓该选手一道题，重新计算名次后再选下一位。每条滚榜至少间隔5秒，文字例如：

```text
蓝毛 50min 通过了A题（+2），名次 7→4。
蓝毛 的B题 3 次未通过，名次 4→4。
```

进度、待发送正文和每群确认都持久化，重启可继续。全部滚完后解封，依次向各算法群发最终排名、所有原题号/链接，再原子结算Rating并私聊参赛者。未完成公开流程不加分，重复任务不重复结算。赛后清空原始提交正文和已完成公告正文，保留必要的成绩、引用ID、发布确认和审计信息。

```env
AQ_INITIAL_RATING=500
```

新用户有初始分，单场涨跌按Perf调整加有界名次加成计算，结果为整数；练习不参与个人Rating。普通 `/ranklist` / `/ranklist` 按个人 AQ Rating 降序，同分按 `IMP → HRD → MED → ESY → CHK` 的练习过题数向量降序；Rating和向量都相同时并列。排行榜纳入有练习过题记录或AQ账户的人，尚无AQ账户的练习用户使用初始分500（可配置）；0AC参赛者与手动设分用户也可上榜。图片保留练习过题数并显示整数AQ分数；带比赛ID的榜单仍按ACM过题数和罚时排名。`/rating` 只显示自己的AQ及按题目难度映射反查的CF/AT粗略对照，并非平台账号预测。超管可执行 `/set rating 用户uid 新rating`，允许整数 -1000000 到 1000000；人工改分独立于比赛结算，留审计记录，不改已开始比赛的赛前Rating快照。

## Contest / Duel Rating 计算核心

题目仍使用固定的AQ难度映射，绝对Perf独立看题目难度和AC结果；未通过100次与0次的Perf相同。个人Rating以Perf为主，叠加有上限的名次附加分，不强制零和。设赛前Rating为R，本场Perf为P，差距g=|P−R|：

```text
权重 w = 0.2 + 0.4 × g / (g + 2800)
表现调整 = 四舍五入((P − R) × w)
名次加成 = 四舍五入(300 × (N + 1 − 2r) / (N + 3))
最终涨跌 = 表现调整 + 名次加成
新 Rating = 原 Rating + 最终涨跌
```

N为有效参赛人数，r为选手占用名次的平均值（并列时取平均位置）。权重随差距平滑地从20%趋近60%，差400时为25%；涨跌对称，两个分量分别按半数远离零的四舍五入取整数。名次加成始终在−300到+300，三人场首尾为+100/−100，单人或全员同名次为0。排名、罚时和其他选手不影响表现调整；只通过名次加成产生有限影响。Rating、Perf、两个分量和最终涨跌都是整数。

例如三人赛前均500、Perf分别为3122/2441/1930且名次依次1/2/3，则表现调整为+1032/+706/+479，名次加成为+100/0/−100，新Rating为1632/1206/879。已经结算的历史成绩不重算、不回滚，管理员可手动设分。

比赛名次依次比较通过数降序、总罚时升序、最后一次首次AC的收件时刻升序；仍相同则并列。封榜中的隐藏AC不能参与公开名次和最后AC时间。名次加成使用最终ACM名次，Perf始终独立计算。

核心函数在 `bot/services/rating.py`：`performance_rating_update`独立计算表现调整，`calculate_rating_changes`增加名次加成，`rate_contest`由题目和AC结果估算Perf后调用，也可供Duel复用。结算事务幂等，已结算比赛删除后不回滚分数；删赛回收对外ID，内部记录保持独立，重用ID不会继承旧成绩。

总榜、个人卡、比赛榜和Rating结算图显示QQ头像；比赛图的头像以小尺寸PNG直接嵌入，不让浏览器联网。下载最多并发6个，整批最多8秒，失败用占位图；不单独落盘保存头像。结算图分别显示表现调整、名次加成与合计；旧结算只显示原有合计，不补造历史分量。图片继续由原有过期缓存机制清理。

`/set rating all 500` 会将所有已知用户重置为500，并持久保存当前Bot的新用户默认分；重启后仍生效，覆盖 `.env` 的初始值。已开始比赛的赛前快照及历史结算不变。榜单分数与名次合并显示为 `500 #3`，名次较小；五档过题数按 `IMP / HRD / MED / ESY / CHK` 排列。 人工改分有审计记录；省略数值时使用当前默认分。`/contest list all` 供超管查看包括结束场次在内的全部未删除比赛。

### 题面、题解与 GPT 请求

新题面不显示模型脚注，也不保留空脚注横线；实际模型记录在缓存元数据的`translation_model`。行内公式图片按原位置恢复，数量不一致时保留原题；不靠清题库或换题修复图片。数学内容先做HTML转义再交MathJax排版，题解复用LaTeX清洗；公式报错不缓存错误图。

四道翻译示例还有配套的Sol high题解，保存在`source/translation_examples.json`，GPT和DeepSeek共用。题解统一为“核心观察、具体做法、为什么可行、复杂度”，不输出程序或伪代码。洛谷题解作为参考，缺少关键讲解时由AI补全；没有参考时根据题面生成。参考原文不会直接作为新题解发出，配图仍缓存并插入正文或附录。DeepSeek回退最多12288输出token，截断报错不缓存。

超管私聊查询比赛榜显示完整实时结果，封榜期间也能看到实际AC与罚时；普通私聊及群内查询仍遵守封榜。查看超管实时榜不会公开成绩、改变滚榜或触发结算。

GPT总时限默认600秒，账号/额度查询仍有15秒时限。取消跨请求冷却：当前请求失败回退DeepSeek，下一请求重新尝试GPT。日志记录超时阶段和耗时，不记录原始认证内容。登录有效与代理连通并不保证每次模型生成都及时完成。

### AI 问答 /ask

在群或私聊用 `/initialize ask:enable` 开启，`/configuration`（`/config`）显示 `ask:enable|disable`。旧 `search:enable` 配置仍能读取，已有权限不变。主命令是 `/ask`，保留 `/search` 兼容；不再注册 `/sea` 或 `/se`。

```text
/ask 300块打八折是多少钱？
/ask 二分查找为啥是log n？
/ask 给我几张《白圣女与黑牧师》海泽莉塔的图片
/ask 这个GIF里颜色怎么变的？ [附图或引用GIF]
/ask 这段视频里发生了什么？ [附件或引用视频]
```

同一个群或同一段私聊里，连续发送的提问会按收到的顺序排队，无需重发。上一条回答和附件发完后再处理下一条。不同会话独立排队，Bot 重启后不会保留未完成的提问。

问题和附件直接交给 GPT。通用知识、计算和识图通常一次就能答完。需要新信息、核实出处或找附件时，GPT 可使用 Codex 的[实时联网搜索](https://developers.openai.com/codex/config-basic#web-search-mode)。服务器不预检索网页，也不爬取网页挑图。

GPT 需要联网却没搜成，或明确要找附件却没拿到直链时，会写出查证任务。系统把任务、原问题和附件交给 DeepSeek Flash，后者可以使用[原生联网工具](https://api-docs.deepseek.com/zh-cn/guides/web_tools#chat-completions-api)检索或阅读链接。GPT 再根据查到的资料整理一次答案，这一步关闭联网，沿用已有附件。整理时 GPT 不可用或额度不足，就直接发 DeepSeek 的回答。若一开始 GPT 就不可用，直接交给 DeepSeek 处理。链接失效或站点限制仍可能导致附件无法下载。

回答图按正文、公式和配图排版后的实际高度截图，不显示参考来源和编号。AI返回的原有配图在相应段落嵌入答案图，额外的图片、GIF和视频最多5个合并转发。GIF在答案图里显示静态预览，转发保留动图；没有可发送附件会明确提示。只下载AI给出的实际附件地址，不从网页装饰图凑数。

引用和直接发送的GIF会抽取多个时刻的画面；视频需安装FFmpeg/ffprobe，按时间均匀抽帧，当前只读取画面、不转录音轨。默认单个GIF最多20MB，视频最多50MB/300秒，每个GIF或视频最多8帧，每次最多5个输入附件、合计24帧。大小、时长、格式或下载失败会给出对应提示。参数见 `.env.example` 的 `ASK_*`。音轨不会被假装识别，抽帧未覆盖的动作也不会声称完整看过。

输入、结果附件仅在内存或临时目录处理，发送或解析后清理，不保存聊天上下文；下载仍验证公共网络地址并限制大小。用户语气示例在 `source/ask_examples.json`，自动测试使用模拟接口，不消耗真实AI额度。

## 本地运行手册

### 1. 先理解整体结构

本项目由两个进程组成：

- SnowLuma：负责接入 QQ 会话，把 QQ 消息转换成 OneBot V11 动作与事件，并提供 WebUI 管理入口。
- NoneBot2：负责运行本项目的 Python 机器人逻辑，收到 `/ping`、`/giveup codeforces easy`、`/submit atcoder check-in ...` 这类命令后返回结果。

也就是说，机器人 QQ 号不是登录到 NoneBot2 里，而是由 SnowLuma 接入 QQ 会话。NoneBot2 只需要和 SnowLuma 建立 OneBot V11 连接。

本项目推荐使用反向 WebSocket：

```text
QQ <-> SnowLuma <-> ws://127.0.0.1:8080/onebot/v11/ws/ <-> NoneBot2
```

SnowLuma 官方仓库：https://github.com/SnowLuma/SnowLuma

### 2. 准备 NoneBot2 的运行环境

要求 Python 3.11 或更高版本，推荐 Python 3.12。当前项目配置为 `>=3.11,<4.0`。题面 PNG 渲染依赖 Playwright Chromium，中文榜单和题面渲染依赖中文字体。

#### 2.1 Ubuntu / Debian 基础依赖

```bash
sudo apt update
sudo apt install -y \
  python3 python3-venv python3-pip \
  git curl ca-certificates build-essential \
  fontconfig
```

Ubuntu 22.04 的系统 `python3` 是3.10；下面的 `python3` 必须先换成已安装的3.11+解释器（例如 `python3.12`），或直接使用上面的一键部署脚本自动检测。

#### 2.2 Python 虚拟环境和项目依赖

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e .
test -f .env || cp .env.example .env
```

#### 2.3 Playwright Chromium 浏览器

题面会先渲染为 HTML，再用 Playwright 截图为 PNG，因此必须安装 Chromium：

```bash
source .venv/bin/activate
python -m playwright install chromium
```

Linux 服务器如果缺少 Chromium 运行库，再执行：

```bash
sudo .venv/bin/python -m playwright install-deps chromium
```

如果你用 systemd 的 `User=user` 运行服务，建议用同一个用户安装 Playwright 浏览器，否则服务进程可能找不到浏览器缓存：

```bash
sudo -u user /opt/AlgoQuest/.venv/bin/python -m playwright install chromium
```

把 `user` 和 `/opt/AlgoQuest` 换成你的实际用户名和项目路径。

#### 2.4 中文字体安装

推荐安装 Noto CJK 字体和 emoji 字体。它能保证题面、榜单、用户名里的中文和表情符号正常显示，避免服务器上出现乱码或方块字。

Ubuntu / Debian：

```bash
sudo apt update
sudo apt install -y fonts-noto-cjk fonts-noto-cjk-extra fonts-noto-color-emoji fonts-dejavu fontconfig
sudo fc-cache -fv
```

RHEL / CentOS / Fedora：

```bash
sudo dnf install -y google-noto-sans-cjk-fonts google-noto-emoji-color-fonts dejavu-sans-fonts dejavu-sans-mono-fonts fontconfig
sudo fc-cache -fv
```

检查字体是否可用：

```bash
fc-match "Noto Sans CJK SC"
fc-match "Noto Color Emoji"
fc-list :lang=zh | head
```

Windows 本地调试通常自带微软雅黑，项目会优先尝试：

```text
C:\Windows\Fonts\msyh.ttc
C:\Windows\Fonts\msyhbd.ttc
```

WSL 会尝试读取：

```text
/mnt/c/Windows/Fonts/msyh.ttc
/mnt/c/Windows/Fonts/msyhbd.ttc
```

### 3. 检查 NoneBot2 配置

默认 `.env` 内容适合本地调试：

```env
DRIVER=~fastapi
HOST=127.0.0.1
PORT=8080
COMMAND_START=["/"]
```

如果你需要指定机器人管理员，把 QQ 号加入 `SUPERUSERS`：

```env
SUPERUSERS=["你的QQ号"]
```

如果你在 SnowLuma 的 OneBot 连接里配置 Access Token，`.env` 中也要设置完全相同的值：

```env
ONEBOT_V11_ACCESS_TOKEN=请换成强随机字符串
```

### 4. 启动 SnowLuma

SnowLuma 是独立程序，不在这个 Python 项目里。它的作用是登录或接入 QQ 会话，并把 QQ 消息按 OneBot V11 协议转发给 NoneBot2。

#### 4.1 下载发行包

前往 SnowLuma Releases 页面下载与你服务器架构匹配的版本：

```text
https://github.com/SnowLuma/SnowLuma/releases
```

官方 README 中的命名规则如下：

```text
Windows x64: SnowLuma-vX.Y.Z-win-x64.zip
Linux x64:   SnowLuma-vX.Y.Z-linux-x64.tar.gz
Linux arm64: SnowLuma-vX.Y.Z-linux-arm64.tar.gz
```

优先下载完整版，完整版内置运行所需 Node.js；Lite 版需要你自己准备 Node.js 22+。

#### 4.2 Windows 启动方式

解压发行包后，运行：

```bat
launcher.bat
```

保持启动窗口运行，然后打开 WebUI。

#### 4.3 Linux 启动方式

解压发行包后进入目录：

```bash
chmod +x launcher.sh
./launcher.sh
```

如果是无人值守服务器，并且你已经阅读并接受 SnowLuma 自身的协议和隐私条款，可以在启动前设置：

```bash
export SNOWLUMA_ACCEPT_EULA=1
export SNOWLUMA_ACCEPT_PRIVACY=1
./launcher.sh
```

这两个变量只用于跳过 WebUI 的协议确认页面，不会写入持久化确认记录。

### 5. 登录或接入机器人 QQ

SnowLuma 启动后，浏览器打开：

```text
http://127.0.0.1:5099
```

初始 WebUI 用户名是：

```text
admin
```

随机密码会打印在 SnowLuma 启动日志里。登录 WebUI 后，按 SnowLuma 页面提示接入已启动的 QQ 进程，并确认机器人 QQ 处于在线状态。

注意事项：

- 建议机器人使用单独 QQ 号，不要直接使用你的主力 QQ。
- 第一次登录或接入可能触发 QQ 设备验证或风控提示，需要按 QQ 客户端提示完成验证。
- `.env` 里的 `SUPERUSERS` 是机器人管理员 QQ 号，不是机器人登录账号。
- SnowLuma 是第三方互操作项目，使用前应阅读其仓库中的 EULA / PRIVACY 说明。

### 6. 启动 NoneBot2

```bash
source .venv/bin/activate
python main.py
```

启动后，NoneBot2 会监听：

```text
ws://127.0.0.1:8080/onebot/v11/ws/
```

启动阶段会检查五个难度的 `cur_state` 和 `next_state` 题目缓存。已有有效缓存时直接复用；缺少缓存、图片文件丢失或 `RENDER_VERSION` 变化时才会重新抓题并完成 PNG 渲染。首次启动或缓存失效时会比普通启动更慢，观察日志中各难度的检查和补题耗时即可。

### 7. 配置 SnowLuma 连接 NoneBot2

在 SnowLuma WebUI 中进入 OneBot 连接配置，添加 WebSocket 客户端，也就是反向 WebSocket：

```text
ws://127.0.0.1:8080/onebot/v11/ws/
```

配置要点：

- 连接类型选择 WebSocket Client / WebSocket 客户端 / 反向 WebSocket。不同版本 UI 文案可能略有差异。
- Access Token 本地调试可以先不填；如果填写，`.env` 中也要设置相同的 `ONEBOT_V11_ACCESS_TOKEN`。
- 保存后启用连接。
- 如果 SnowLuma 和 NoneBot2 不在同一台机器上，URL 里的 `127.0.0.1` 要改成 NoneBot2 所在机器的可访问 IP 或域名。

保存并启用后，QQ 中向机器人发送 `/ping`，如果返回 `pong`，说明链路已打通。

### 8. 推荐启动顺序

本地调试时建议按这个顺序来：

1. 启动 SnowLuma。
2. 在 SnowLuma WebUI 中确认机器人 QQ 已在线。
3. 启动 NoneBot2：

```bash
source .venv/bin/activate
python main.py
```

4. 在 SnowLuma WebUI 中启用 OneBot V11 反向 WebSocket。
5. 用另一个 QQ 给机器人发：

```text
/ping
```

收到 `pong` 即表示成功。

### 9. 常见问题排查

#### 看不到 WebUI 地址

SnowLuma WebUI 默认地址是：

```text
http://127.0.0.1:5099
```

如果打不开，先看 SnowLuma 启动日志，确认实际监听端口和随机管理员密码。

#### WebUI 打不开

检查：

- SnowLuma 进程是否还在运行。
- WebUI 地址和端口是否复制完整。
- 本机浏览器访问本机 SnowLuma 时使用 `127.0.0.1`。
- 远程服务器上的 SnowLuma 不要直接用本机浏览器访问服务器的 `127.0.0.1`，需要 SSH 隧道，见远程部署部分。

#### 反向 WebSocket 连接失败

检查：

- NoneBot2 是否已经启动。
- NoneBot2 日志里是否显示监听 `127.0.0.1:8080`。
- SnowLuma 里填写的 URL 是否完全是：

```text
ws://127.0.0.1:8080/onebot/v11/ws/
```

- 如果配置了 Token，SnowLuma 和 `.env` 中的 Token 必须一致。
- 如果 SnowLuma 在容器里，而 NoneBot2 在宿主机，`127.0.0.1` 可能指向容器自身，需要改成宿主机可访问地址。

#### SnowLuma 提示 `PTRACE_ATTACH ... Operation not permitted`

这表示 SnowLuma 已经找到 QQ 进程，但 Linux 内核拒绝了 Hook 注入。最常见于 SnowLuma 通过 systemd 启动时没有 `CAP_SYS_PTRACE` 权限，或者 QQ 与 SnowLuma 不是同一个 Linux 用户运行。

先确认 QQ 和 SnowLuma 的运行用户。下面的 `814` 替换为日志里的 QQ PID：

```bash
ps -eo user,pid,ppid,cmd | grep -Ei 'qq|snowluma|launcher|node' | grep -v grep
ps -o pid,ppid,user,euser,group,cmd -p 814
```

QQ、SnowLuma 和启动脚本建议都使用同一个普通用户，例如 `ubuntu`，不要一会儿用 `sudo`、一会儿用普通用户启动。修改服务中的 `User`、`Group` 和路径后，确保 SnowLuma 目录可写：

```bash
sudo chown -R ubuntu:ubuntu /home/ubuntu/SnowLuma
sudo chmod -R u+rwX /home/ubuntu/SnowLuma
sudo chmod +x /home/ubuntu/SnowLuma/launcher.sh
```

如果使用下方的 systemd 服务示例，它已经包含最小的 `CAP_SYS_PTRACE` 权限：

```ini
AmbientCapabilities=CAP_SYS_PTRACE
CapabilityBoundingSet=CAP_SYS_PTRACE
```

修改服务后重新加载并重启：

```bash
sudo systemctl daemon-reload
sudo systemctl restart snowluma
sudo journalctl -u snowluma -f
```

如果服务文件中存在下面这一项，请删除或改为 `false`，否则可能禁止 capability 生效：

```ini
NoNewPrivileges=true
```

仍然失败时，检查系统的 Yama ptrace 限制：

```bash
cat /proc/sys/kernel/yama/ptrace_scope
```

可以先临时放开限制验证问题：

```bash
sudo sysctl -w kernel.yama.ptrace_scope=0
sudo systemctl restart snowluma
```

确认确实是该限制导致后，如需永久保留：

```bash
sudo nano /etc/sysctl.d/99-snowluma-ptrace.conf
```

写入：

```conf
kernel.yama.ptrace_scope = 0
```

应用配置：

```bash
sudo sysctl --system
```

成功后 SnowLuma 日志应重新出现：

```text
[Hook] pipe connected: PID=...
```

如果 QQ 或 SnowLuma 运行在 Docker 容器中，还需要在创建容器时增加 `SYS_PTRACE` capability；仅修改宿主机的 `ptrace_scope` 可能不够。

#### QQ 发了 `/ping` 没反应

检查：

- 发送对象是不是机器人 QQ，而不是你自己的 QQ。
- 机器人 QQ 是否仍然在线。
- SnowLuma 是否收到了消息。
- NoneBot2 控制台是否有收到事件日志。
- 命令前缀是否是 `/`，当前只配置了斜杠命令。

## 一键部署（Windows / Linux）

仓库根目录提供 `deploy.sh` 和 `deploy.ps1`。脚本从当前项目目录安装，不会自动拉取 Git，也不会覆盖现有 `.env`；重新部署前先同步代码与 `source/`。首次需要在 `.env` 中填写真实 `SUPERUSERS` 和 `DEEPSEEK_API_KEY`。不存在 `.env` 时脚本会从示例创建，并明确提示要补齐的配置，不会把密钥或 Cookie 打到安装日志中。

安装过程按 **11 个步骤实时输出进度**，包括系统依赖、Python 环境、pip 安装、Chromium 下载、渲染检查、SnowLuma、托管配置和启动。默认完成后继续跟随 Bot 与 SnowLuma 日志，可直接看到题库下载、翻译、预热与 QQ 连接情况；按 `Ctrl+C` 结束看日志，后台托管仍会运行。安装日志另存到 `logs/deploy-*.log`。

### Python版本与依赖检测

最低要求 **Python 3.11**，推荐 **Python 3.12**。Bot托管统一通过 `scripts/run_bot.py` 启动：systemd或WinSW每次启动、异常自动重启前，都会检查运行环境、pip依赖、配置和无头Chromium；失败就停止本次启动，把缺失项写到托管日志。这个启动检查不下载资源、不调用AI，也不发QQ消息。修复后重启服务即可。

脚本会先检查解释器版本、venv/ensurepip、SSL、SQLite，以及已有 `.venv` 是否属于所选Python；通过检查后才停止现有Bot服务。安装依赖后自动运行 `pip check` 和关键模块导入检查，再实际启动无头Chromium验证渲染环境。任一步失败都会停止部署并在当前步骤输出原因，不会带着缺失依赖启动Bot。

Linux优先选择现有3.12解释器，再检查3.13、3.11及系统python3；没有合适解释器时，从已配置apt源尝试安装新版Python及对应venv包。Ubuntu 22.04的默认Python是3.10，若软件源也没有新版，需要先自行安装3.11+，再用 `--python /path/to/python3.12` 指定；脚本不会修改系统python3指向或添加第三方源。`--skip-system-deps` 仅跳过系统包安装，版本、Python依赖及浏览器检查照常执行。

从旧Python迁移时，已有 `.venv` 不会混用新解释器。按提示显式重建：

```bash
bash deploy.sh --python /usr/bin/python3.12 --rebuild-venv
```

```powershell
.\deploy.ps1 -PythonPath C:\Python312\python.exe -RebuildVenv
```

这两个命令只重建Python环境，保留 `.env` 和 `data/`。不需要清空业务数据，勿为升级Python添加 `--reset-data` / `-ResetData`。

也可手动检查当前环境（不会启动Bot、调用AI或发送QQ消息）：

```bash
.venv/bin/python scripts/deploy_support.py runtime-check --venv .venv
.venv/bin/python scripts/deploy_support.py dependency-check
```

Windows将命令中的 `.venv/bin/python` 替换为 `.\.venv\Scripts\python.exe`。这两项检查不发网络请求；Chromium和MathJax检查仍在后续部署步骤执行。

### SnowLuma 下载源与首次登录

先尝试 `https://github.com/SnowLuma/SnowLuma`，不可用时自动切换到指定备用源：

```text
https://git.hoshizukimio.com/HoshizukiMio/SnowLuma
```

安装器显示实际选用的来源、平台和文件名；有 SHA-256 摘要或 `checksums.sha256` 时校验下载内容。2026-11-24 已核对备用源可提供 v2.4.2 的 Windows x64、Linux x64/arm64 完整包。也可传入已有完整安装包。**已有目录中存在 launcher 时直接复用，不覆盖 SnowLuma 的登录状态和配置。** 后续版本升级可使用下面的独立更新方式。

默认 SnowLuma 放在项目 `.snowluma/`；Linux 若已有 `/opt/SnowLuma/launcher.sh` 则优先复用 `/opt/SnowLuma`。可通过参数指定实际目录。QQ 客户端需事先安装，QQ 登录、协议确认和 OneBot 配置在 WebUI 中完成，脚本不代替用户自动同意 SnowLuma 协议。

安装/复用 SnowLuma 后会直接显示登录地址，默认：

```text
http://127.0.0.1:5099/
```

初始账号为 `admin`，初始密码见当次 SnowLuma 启动日志。远程服务器同时显示 SSH 隧道命令，例如在自己的电脑上运行：

```bash
ssh -L 5099:127.0.0.1:5099 ubuntu@服务器IP
```

保持隧道连接，再打开上面的本机链接。已有 `config/webui.json` 的端口配置会用于生成链接；也可通过 `--webui-port` / `-WebUiPort` 指定显示端口，最终以 SnowLuma 启动日志为准。SSH 非 22 端口时在命令中补上 `-p 端口`。脚本不会自动向公网开放 WebUI。

### Linux：Ubuntu 24.04+ / Debian 12+ 与 systemd（22.04需另装新版Python）

在准备运行 QQ 的普通用户下，将代码放到该用户可访问的位置，填写 `.env` 后运行：

```bash
cd ~/AlgoQuest
bash deploy.sh --ssh-target ubuntu@服务器IP
```

系统安装和服务管理阶段会使用 sudo。Bot 和 SnowLuma 分别托管为 `algoquest.service` 与 `snowluma.service`，支持开机启动与异常重启；SnowLuma 服务具有 QQ 接入所需的 `CAP_SYS_PTRACE`。**服务用户应与 QQ 进程用户一致。** 默认使用当前调用用户或 `SUDO_USER`；从 root 部署时可显式选择：

```bash
sudo bash deploy.sh --user ubuntu --snowluma-dir /opt/SnowLuma --ssh-target ubuntu@服务器IP
```

项目放在 `/root/` 时，普通服务用户一般无法读取，应先放到 `/opt/AlgoQuest` 等可访问目录。已有完整安装包可这样部署：

```bash
bash deploy.sh --snowluma-archive /path/to/SnowLuma-v2.4.2-linux-x64.tar.gz
```

如果只想重新部署 Bot、继续由原方式运行 SnowLuma：

```bash
bash deploy.sh --bot-only
```

常用参数：`--python /path/to/python3`、`--service 名称`、`--snowluma-service 名称`、`--no-follow`、`--no-start`、`--skip-system-deps`。`--plan` 仅显示计划，不修改文件、安装包或服务。

安装后查看状态和日志：

```bash
sudo systemctl status algoquest snowluma --no-pager
sudo journalctl -u algoquest -u snowluma -f
```

### Windows：Windows 服务 + SnowLuma 登录任务

将项目克隆/复制到本机磁盘，例如 `D:\AlgoQuest`，不要直接从 WSL/网络共享路径安装 Windows 服务。在 **管理员 PowerShell** 中运行：

```powershell
cd D:\AlgoQuest
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy.ps1
```

脚本优先使用现有 64 位 Python 3.11+（优先3.12）；缺少兼容版本时通过 winget 安装 Python 3.12。无 winget 的 Windows Server 需先安装 64 位 Python，或通过 `-PythonPath C:\Python312\python.exe` 指定已有解释器。

Bot 使用 **WinSW Windows 服务**托管，服务名默认 `algoquest`，自动启动并在异常时重启。WinSW 2.12.0 从官方 GitHub Release 下载到 `.service/`，默认按 LocalSystem 运行；Chromium 固定安装在项目 `.playwright-browsers/`，避免交互用户与服务账户使用不同的浏览器缓存。

SnowLuma 使用 **当前 Windows 用户的交互式计划任务**，任务名默认 `algoquest-snowluma`，登录后隐藏运行、退出后重新启动。这样它能接入同一用户会话中的 QQ，避免 Windows 服务 Session 0 隔离导致收不到 QQ 消息。QQ 和该用户会话仍需在线；Windows Bot 服务本身不依赖用户登录。

复用现有 SnowLuma 或使用本地完整包：

```powershell
.\deploy.ps1 -SnowLumaDir C:\SnowLuma
.\deploy.ps1 -SnowLumaArchive C:\Downloads\SnowLuma-v2.4.2-win-x64.zip
```

常用参数：`-BotOnly`、`-NoFollow`、`-NoStart`、`-ServiceName 名称`、`-WebUiPort 5099`、`-SshTarget user@服务器IP`。`-Plan` 只显示计划。直接运行 `.ps1` 遇到执行策略限制时，使用上面的 `powershell.exe -ExecutionPolicy Bypass -File ...` 命令，对当前进程生效即可。

查看状态：

```powershell
Get-Service algoquest
Get-ScheduledTask -TaskName algoquest-snowluma
Get-Content .\logs\algoquest.out.log -Tail 60 -Wait
```

Bot 的 stdout/stderr、WinSW wrapper 日志和 SnowLuma 的分次启动日志都在 `logs/`。默认安装器会同时跟随两个程序的日志，方便查看首次 WebUI 密码。

### 干净重部署与卸载托管

普通部署保留运行数据。明确要清空当前项目 `data/`、重建 Python 环境时：

```bash
bash deploy.sh --reset-data --rebuild-venv
```

```powershell
.\deploy.ps1 -ResetData -RebuildVenv
```

重置前会先停止对应 Bot 服务；清理只允许项目根目录下的真实 `data/` 或 `.venv/`。`ALGOQUEST_DATA_DIR` 指到外部目录，或目录被重定向时会拒绝自动清理，以免删除别处的数据。**`--reset-data` / `-ResetData` 会删除榜单、群配置、黑名单、收藏、表情绑定及所有缓存，不生成备份。** `.env` 和 `source/` 保留。

卸载这两个脚本管理的服务/计划任务，保留项目文件、登录状态、配置与数据：

```bash
bash deploy.sh --uninstall
```

```powershell
.\deploy.ps1 -Uninstall
```

附加 `--bot-only` / `-BotOnly` 则只卸载 Bot 托管。卸载不会删除整个项目目录或 SnowLuma 安装目录。服务名对应其他项目目录时会拒绝覆盖，先指定正确的名称与目录。

### 数据实际保存位置

- 当前 Bot 业务数据集中在 `ALGOQUEST_DATA_DIR`，默认项目 `data/`：包括榜单、群配置、私聊授权、黑名单、表情绑定、收藏数据库、题库、题面/题解/配图与 MathJax 缓存。
- `.env` 保存个人设置、API Key、Cookie；`source/` 保存个人 `/ping` 图片；`.private/` 保存本地私有归档，它们都独立于 `data/`。
- SnowLuma/QQ 的登录状态、消息数据库、配置在各自安装/用户目录；清空 Bot 的 `data/` 不会注销 QQ 或清空它们。
- `.venv/`、`.playwright-browsers/`、`.service/` 属于安装文件；`logs/` 与系统 journal、`__pycache__/`、`.pytest_cache/` 等也在 `data/` 之外。
- 旧版本可能遗留根目录 `guild1.db`、`guild1.db-wal`、`guild1.db-shm`；当前代码不读取这些文件，本次本地清理已移除它们。

托管状态 `Running/active` 仅表示进程已启动。题库抓取、翻译和缓存预热在后台进行，不阻塞 QQ 和反向 WebSocket 连接；已有完整缓存可以直接使用，缺失档位会继续补齐。`Problem startup ensure finished` 表示首轮预热结束，服务启动和 QQ 连接状态请分别查看 `Application startup complete` 及 OneBot 的连接日志。

## 远程服务器部署手册（手工步骤与排错）

### 1. 服务器基础环境

建议准备：

- Linux 服务器，推荐 Ubuntu 24.04+ 或 Debian 12+；Ubuntu 22.04 需额外准备 Python 3.11+。
- Python 3.11+，推荐 3.12。
- 可长期运行 SnowLuma 的环境。
- 一个专门运行机器人的普通用户，不建议直接使用 `root` 长期运行。

### 2. 从零 SSH 连接服务器

下面假设服务器公网 IP 是 `1.2.3.4`，登录用户是 `root`。如果你的云厂商给的是普通用户，例如 `ubuntu`、`debian`、`ecs-user`，把命令里的 `root` 换成实际用户名。

#### 2.1 确认服务器连接信息

在云服务器控制台确认：

- 公网 IP 或域名。
- SSH 端口，默认是 `22`。
- 登录用户名。
- 登录方式：密码登录或 SSH 密钥登录。
- 安全组/防火墙已放行 TCP `22` 端口。

#### 2.2 第一次尝试连接

默认端口：

```bash
ssh root@1.2.3.4
```

非默认端口，例如 `2222`：

```bash
ssh -p 2222 root@1.2.3.4
```

第一次连接时会看到主机指纹确认，输入 `yes`。如果服务器允许密码登录，随后输入服务器登录密码。

#### 2.3 使用 SSH 密钥登录

如果本机还没有 SSH key，先生成一个：

```bash
ssh-keygen -t ed25519 -C "algoquest"
```

一路回车即可。默认会生成：

```text
~/.ssh/id_ed25519
~/.ssh/id_ed25519.pub
```

把公钥加入服务器。服务器支持密码登录时，可以用：

```bash
ssh-copy-id root@1.2.3.4
```

如果 `ssh-copy-id` 不可用，就手动查看本机公钥：

```bash
cat ~/.ssh/id_ed25519.pub
```

复制输出内容，在云服务器控制台的 SSH 密钥管理里绑定到服务器，或登录服务器后追加到：

```text
~/.ssh/authorized_keys
```

之后用密钥连接：

```bash
ssh -i ~/.ssh/id_ed25519 root@1.2.3.4
```

#### 2.4 常见 SSH 报错

`Permission denied (publickey)` 表示服务器要求密钥登录，但你当前没有提供可用私钥。按顺序检查：

- 云服务器控制台是否已经给这台机器绑定了你的公钥。
- 本机是否使用了正确私钥：`ssh -i ~/.ssh/id_ed25519 root@1.2.3.4`。
- 用户名是否正确，很多镜像默认不是 `root`，而是 `ubuntu`、`debian` 或 `ecs-user`。
- 服务器安全组是否放行 SSH 端口。
- 如果你改过 SSH 端口，命令里是否加了 `-p 端口号`。

可以加 `-v` 查看 SSH 具体用了哪些 key：

```bash
ssh -v -i ~/.ssh/id_ed25519 root@1.2.3.4
```

`Connection timed out` 通常是 IP、端口、安全组或服务器防火墙问题。

`Host key verification failed` 通常是服务器重装后主机指纹变化。确认服务器确实是你的机器后，删除旧记录再连接：

```bash
ssh-keygen -R 1.2.3.4
ssh root@1.2.3.4
```

#### 2.5 通过 SSH 隧道打开 SnowLuma WebUI

服务器上的 SnowLuma WebUI 通常只监听服务器自己的 `127.0.0.1:5099`。本机浏览器不能直接访问服务器的 `127.0.0.1`，需要开 SSH 端口转发：

```bash
ssh -L 5099:127.0.0.1:5099 root@1.2.3.4
```

保持这个 SSH 窗口不要关闭，然后在本机浏览器打开：

```text
http://127.0.0.1:5099
```

如果 SnowLuma 日志里显示的端口不是 `5099`，就把两处端口都改成日志里的实际端口：

```bash
ssh -L 5100:127.0.0.1:5100 root@1.2.3.4
```

如果服务器 SSH 端口不是 `22`，同时加 `-p`：

```bash
ssh -p 2222 -L 5099:127.0.0.1:5099 root@1.2.3.4
```

### 3. 上传项目

将项目上传到服务器，例如：

```bash
scp -r AlgoQuest user@server:/opt/AlgoQuest
```

已有服务器目录时，推荐用 `rsync` 增量同步代码，并保留服务器本地的 `.env`、`.venv` 和运行数据：

```bash
rsync -az --delete \
  --exclude '.venv/' --exclude '.env' --exclude '.private/' --exclude 'data/' --exclude '__pycache__/' \
  ./ user@server:/opt/AlgoQuest/
```

进入项目目录并安装依赖：

```bash
cd /opt/AlgoQuest
sudo apt update
sudo apt install -y \
  python3 python3-venv python3-pip \
  git curl ca-certificates build-essential \
  fontconfig fonts-noto-cjk fonts-noto-cjk-extra fonts-dejavu
sudo fc-cache -fv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e .
python -m playwright install chromium
test -f .env || cp .env.example .env
```

如果 Playwright 提示服务器缺少 Chromium 运行库，再执行：

```bash
sudo .venv/bin/python -m playwright install-deps chromium
```

如果后续用 systemd 的 `User=user` 运行 bot，浏览器最好也用同一个用户安装：

```bash
sudo -u user /opt/AlgoQuest/.venv/bin/python -m playwright install chromium
```

### 4. 在服务器安装并启动 SnowLuma

从 SnowLuma Releases 下载 Linux 发行包，推荐完整版：

```text
https://github.com/SnowLuma/SnowLuma/releases
```

上传或直接下载到服务器后，解压到固定目录，例如：

```bash
sudo mkdir -p /opt/SnowLuma
sudo tar -xzf SnowLuma-vX.Y.Z-linux-x64.tar.gz -C /opt/SnowLuma --strip-components=1
cd /opt/SnowLuma
chmod +x launcher.sh
```

启动：

```bash
SNOWLUMA_ACCEPT_EULA=1 SNOWLUMA_ACCEPT_PRIVACY=1 ./launcher.sh
```

如果你不想用环境变量跳过确认，就直接执行 `./launcher.sh`，然后进入 WebUI 完成确认。

建议后续也给 SnowLuma 单独做 systemd 服务或 tmux/screen 托管，确保 SSH 断开后进程不会退出。

### 5. 修改服务端配置

如果 SnowLuma 和 NoneBot2 在同一台服务器上，可以继续使用：

```env
HOST=127.0.0.1
PORT=8080
```

如果 SnowLuma 在另一台机器上，需要让 NoneBot2 监听外部地址：

```env
HOST=0.0.0.0
PORT=8080
ONEBOT_V11_ACCESS_TOKEN=请换成强随机字符串
```

同时在服务器安全组或防火墙中只放行必要来源 IP，避免把无 Token 的 OneBot 入口暴露到公网。

### 6. 服务器 SnowLuma 连接地址

同机部署：

```text
ws://127.0.0.1:8080/onebot/v11/ws/
```

跨机器部署：

```text
ws://服务器IP或域名:8080/onebot/v11/ws/
```

跨机器部署时建议配置 Access Token，并确保 SnowLuma 和 `.env` 中的 Token 一致。

### 7. 服务器接入机器人 QQ

服务器上同样是 SnowLuma 负责接入机器人 QQ。常见流程是：

1. 在服务器启动 SnowLuma。
2. 查看 SnowLuma 日志中的 WebUI 随机管理员密码。
3. 如果 WebUI 只监听 `127.0.0.1`，可以用 SSH 端口转发在本机浏览器打开：

```bash
ssh -L 5099:127.0.0.1:5099 user@server
```

然后访问：

```text
http://127.0.0.1:5099
```

4. 在 WebUI 中接入机器人 QQ，并确认账号在线。
5. 登录完成后，再添加并启用 OneBot V11 反向 WebSocket 连接。

不要把 SnowLuma WebUI 直接无保护暴露到公网；如果必须远程访问，至少使用防火墙、反向代理认证或 SSH 隧道。

### 8. 使用 systemd 托管 NoneBot2

创建服务文件：

```bash
sudo nano /etc/systemd/system/algoquest.service
```

填入：

```ini
[Unit]
Description=AlgoQuest NoneBot2 Service
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/AlgoQuest
ExecStart=/opt/AlgoQuest/.venv/bin/python /opt/AlgoQuest/main.py
Restart=always
RestartSec=5
User=user
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

把 `User=user` 和 `/opt/AlgoQuest` 替换为你的实际用户和路径，然后执行：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now algoquest
sudo systemctl status algoquest
```

查看日志：

```bash
journalctl -u algoquest -f
```

### 9. 使用 systemd 托管 SnowLuma

如果你把 SnowLuma 放在 `/opt/SnowLuma`，可以创建服务文件：

```bash
sudo nano /etc/systemd/system/snowluma.service
```

填入：

```ini
[Unit]
Description=SnowLuma QQ OneBot Bridge
After=network.target

[Service]
Type=simple
User=ubuntu
Group=ubuntu
WorkingDirectory=/opt/SnowLuma
ExecStart=/opt/SnowLuma/launcher.sh
Restart=always
RestartSec=5
Environment=HOME=/home/ubuntu
Environment=SNOWLUMA_ACCEPT_EULA=1
Environment=SNOWLUMA_ACCEPT_PRIVACY=1
AmbientCapabilities=CAP_SYS_PTRACE
CapabilityBoundingSet=CAP_SYS_PTRACE

[Install]
WantedBy=multi-user.target
```

把 `ubuntu`、`/home/ubuntu` 和 `/opt/SnowLuma` 换成你的实际用户及安装路径。QQ 和 SnowLuma 必须使用同一个 Linux 用户运行；如果服务中配置了 `NoNewPrivileges=true`，请删除该行。启用：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now snowluma
sudo systemctl status snowluma
```

查看 SnowLuma 日志：

```bash
journalctl -u snowluma -f
```

### 10. 使用脚本更新 SnowLuma

项目根目录提供了 `update_snowluma.sh`。脚本会先读取 GitHub 最新正式版，主源不可用时自动使用上面指定的 `git.hoshizukimio.com/HoshizukiMio/SnowLuma` 备用源；识别 `x86_64` / `arm64`，下载对应的 Linux 完整版，并使用 Release 摘要或 `checksums.sha256` 校验。更新前会创建完整备份，保留配置、登录状态、日志和数据库；如果新服务无法启动，会自动回滚。

先把脚本随项目同步到服务器，然后赋予执行权限：

```bash
cd /opt/AlgoQuest
chmod +x update_snowluma.sh
```

如果 SnowLuma 安装在 `/opt/SnowLuma`，服务名是 `snowluma.service`，直接执行：

```bash
sudo ./update_snowluma.sh
```

如果 SnowLuma 安装在此前使用的 `/home/ubuntu/SnowLuma`：

```bash
sudo ./update_snowluma.sh \
  --install-dir /home/ubuntu/SnowLuma \
  --service snowluma.service \
  --owner ubuntu:ubuntu
```

只检查当前版和最新版，不执行更新：

```bash
./update_snowluma.sh --check --install-dir /home/ubuntu/SnowLuma
```

安装指定版本或强制重装当前版本：

```bash
sudo ./update_snowluma.sh --version v1.14.17
sudo ./update_snowluma.sh --force
```

如果服务器直连 GitHub 下载发行包很慢，而本机 Mihomo 已监听 `7890`，只让本次更新经过代理：

```bash
sudo ./update_snowluma.sh --proxy http://127.0.0.1:7890
```

也可以使用环境变量 `SNOWLUMA_DOWNLOAD_PROXY`。代理只用于读取 GitHub Release 信息和下载压缩包。

默认保留最近 3 份备份，位置是 SnowLuma 安装目录同级的 `snowluma-backups/`。可以调整数量和路径：

```bash
sudo ./update_snowluma.sh \
  --keep 5 \
  --backup-dir /home/ubuntu/snowluma-backups
```

更新完成后检查：

```bash
sudo systemctl status snowluma --no-pager
sudo journalctl -u snowluma -n 100 --no-pager
```

脚本只更新 SnowLuma，不会更新或重启 QQ 客户端。SnowLuma 重启期间 OneBot WebSocket 会短暂断开，恢复后 NoneBot2 会自动重新连接。不要在 SnowLuma 正在更新时手动运行另一份 `launcher.sh`。

### 11. 服务器推荐启动顺序

服务器上建议按这个顺序确认：

1. 启动 SnowLuma。
2. 通过 SSH 隧道打开 SnowLuma WebUI。
3. 接入机器人 QQ 并确认在线。
4. 启动或重启 NoneBot2 systemd 服务：

```bash
sudo systemctl restart algoquest
sudo systemctl status algoquest
```

5. 在 SnowLuma WebUI 中启用 OneBot V11 反向 WebSocket。
6. 用另一个 QQ 发送 `/ping`。
7. 如果没有返回，分别查看 NoneBot2 和 SnowLuma 日志：

```bash
journalctl -u algoquest -f
journalctl -u snowluma -f
```

## 后续功能开发约定

- 新功能优先放在 `bot/plugins/` 下，按功能拆分插件。
- 随机题和提交评审功能后续建议拆成题库服务、提交解析、沙箱评测、结果回传四部分，避免全部塞进一个插件。

## 许可证

本项目使用 MIT License，详见 [LICENSE](LICENSE)。

## 参考文档

- NoneBot2 文档：https://nonebot.dev/
- NoneBot OneBot 适配器文档：https://onebot.adapters.nonebot.dev/
- SnowLuma 文档与 Releases：https://github.com/SnowLuma/SnowLuma
- AtCoder Problems API：https://github.com/kenkoooo/AtCoderProblems/blob/master/doc/api.md

比赛默认`CONTEST_FLASH_FIRST_ENABLED=false`，直接GPT优先。如主动设为true，可恢复Flash首判、GPT复核的可选模式。GPT不可用时复用已经得到的Flash结果，不再请求Flash；第一阶段0.4门槛不会因回退被重新按0.3解释。新翻译强调自然中文和准确说明变量/指代/操作顺序，不改题意或加入解法提示；新题解解释每步目的、公式含义与关键联系，保留参考配图。已有题目与正文缓存不因调整模型自动换题。
