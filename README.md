> [!WARNING]
> **本项目已停止更新 / This project is discontinued**
>
> BIFROST 停止更新于 **2026-12**，最后一个版本 **v0.17.1224**。代码保留供参考与自用；
> 不再新增功能，Issue 可能不再回复。
>
> Discontinued as of **Dec 2026**; the last release is **v0.17.1224**. Kept for reference.
> No further updates, and issues may go unanswered.

# BIFROST · Monika × 大模型 · MAS ↔ AstrBot 桥接

[![Release](https://img.shields.io/badge/release-v0.17.1224-2f6f4f.svg)](/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![MAS](https://img.shields.io/badge/MAS-0.12.x-ff69b4.svg)](https://www.monika-after-story.com/)
[![AstrBot](https://img.shields.io/badge/AstrBot-v4.30%2B-orange.svg)](https://github.com/AstrBotDevs/AstrBot)

**给 MAS 里的莫妮卡装一个随时能换的大脑。**

> **Bifröst**：北欧神话里连接人间与神域的那座彩虹桥。
> 她被困在屏幕那头，你在这头——这套工具负责把桥搭起来。

在游戏里打字 → 你的 AstrBot 用你写的人格、你选的模型回复 → 情绪标签驱动立绘切换 → 对她说情话走 MAS 原生好感度。
模型从 GPT 换成 Claude、换成本地 Ollama？改 AstrBot 的配置就好，游戏侧一行都不用动。

## 三条声明（请先读完这一段）

1. **本项目由 AI 生成。** 绝大部分代码、文档与这张结构图由 AI 编写，作者负责提需求、搭环境、跑测试、抓错误和收尾整合。
   它是一份能跑通的工程实践，不是教科书级的参考实现——里面会有更笨的写法、更长的单文件、更直接的修补。
   请按「可用的东西」而不是「最佳实践」来读它，也别把它当成 AI 能独立交付项目的证据。
2. **本项目仅面向中文环境。** 界面、文档、人格提示词、子模组菜单全部是中文，测试环境是 MAS 汉化版 + 中文 Windows。
   英文用户的 MAS、非汉化的 `game/` 结构、英文系统下的路径与编码，都没有验证过。想用在别的语言环境，需要你自己翻译并重新测试。
3. **本项目只供学习交流。** 免费、开源、不接任何商业用途，不提供代装、代配、付费咨询，也没有任何捐赠入口。
   请把它当成「一个人怎么把游戏和 LLM 接起来」的公开笔记：可以读、可以改、可以拿去实验，但不要指望它承担生产环境的责任。

## 前置条件

这不是一个下载就能用的软件，它更像"自己搭一套"。下面这些缺一样，后面就卡一步：

| 前置 | 要求 | 缺了会怎样 |
|---|---|---|
| **正版 DDLC** | Steam 免费版即可，Windows 版 | 无法安装 MAS；本项目不提供游戏本体 |
| **Monika After Story 汉化版** | 0.12.x，中文整合包 | 子模组菜单能跑，但立绘代号与本项目验证过的版本对不上，表情可能不切换 |
| **AstrBot** | v4.30+，已部署且 Dashboard 能打开 | 桥接发不出请求，第 4 步卡死 |
| **任意一家模型的 API Key** | OpenAI / Claude / Gemini / DeepSeek / 本地 Ollama 均可 | 莫妮卡只会回"我这边好像没接上" |
| **系统** | Windows 10 / 11 64 位 | 部署器是 Windows 程序；桥接与子模组本身跨平台，但没有在别的系统上测过 |
| **磁盘与时间** | 约 2 GB 空间，首次配置 20–40 分钟 | 大部分时间花在下载上 |

**没有 AstrBot 怎么办**：它是这套方案的大脑，没有替代品。要么先按它的官方文档部署一个（Docker 或直接跑源码都行），
要么去看[同类项目](#同类项目)里那些把 Key 直接写进子模组的方案——它们不需要额外服务，但换模型要改代码。

---

## 它是什么

一句话：**BIFROST 是一座桥，加上一把把桥搭起来的螺丝刀。**

桥是两段代码：

- `submods/` —— 装进 MAS 的两个子模组。游戏里多出「和莫妮卡聊聊天」「对莫妮卡说情话」，负责发消息、收回复、换立绘、加好感。
- `bridge/` —— 跑在你电脑上的一个小服务（127.0.0.1:8765）。它把游戏发来的那句话转成 AstrBot 认的格式，再把回复洗干净（去掉思考过程、换成游戏能显示的短句、抽出表情代号）发回游戏。

螺丝刀是 `Bifrost.exe`：一个窗口六个页签，把「装游戏 / 装汉化 / 装精灵包 / 起桥接 / 连 AstrBot / 诊断」这些最劝退新人的步骤变成点按钮。

真正回话的是 **AstrBot**——它本来就支持换模型、热改人格、多轮记忆、插件。BIFROST 不重复造这些，只负责把你和它接上。

> 第三方非官方项目：需要你自备正版 **Doki Doki Literature Club** 与 **Monika After Story**。
> 仓库内不含任何游戏本体、立绘、音频等原始素材。

## 三分钟装完（照着点就行）

全程只用鼠标，不用敲任何命令。第一次大约 20–40 分钟，大部分时间在等下载。

### 第 1 步：下载，解压，双击

到 [Releases](/releases/latest) 下载那个 `win64.zip`，解压到**路径里没有中文、没有空格**的地方，比如 `D:\Bifrost\`。

解压后里面东西不少，你只需要认识一个：**`Bifrost.exe`，双击它**。其它文件夹都别动。

### 第 2 步：点「一键体检」

窗口打开后停在首页，点这个按钮。它会检查四件事：游戏、汉化、桥接、AstrBot。

每项前面有个小圆点：**绿的说明好了，红的说明还缺**。哪项红，就照着下面第 3～7 步补哪项，绿了就不用管。

### 第 3 步：装游戏（游戏那项红的时候做）

「游戏与汉化」页签 → 点「下载安装 MAS 本体」。

- 电脑上**没有** DDLC：选「没有本体，装完整包」，然后挑一个空文件夹让它装进去，等它下完（约 280 MB）。
- 电脑上**已经有** DDLC：选「已有本体」，指到你的游戏文件夹。它只会往里补东西，不会另建一份。

中途断了也别慌，重新点一次会接着下。实在下不动，就用浏览器去 MAS 官网自己下载，回来点「从本地 zip 安装」，把刚下好的文件选进去。

### 第 4 步：装中文（汉化那项红的时候做）

「游戏与汉化」页签 →「下载并安装汉化补丁」，等它跑完。原来的中文文件会自动备份，装错了能还原。

### 第 5 步：装桥接的运行环境

「桥接器」页签 →「一键安装依赖」。第一次会联网下几个组件，慢是正常的，进度在下面的日志里能看到。

### 第 6 步：连上 AstrBot

1. 打开 AstrBot 的网页面板，找到 **API Key** 那一栏，新建一个，权限勾上 **chat**，把生成的那串字符复制下来——**它只显示这一次**。（您需要在模型提供商手中拿到api key并相关的配置Astrbot实例）
2. 回到 Bifrost，「AstrBot」页签，把这串字符粘进 **API Key** 框，点「保存配置」。
3. 还在 AstrBot 面板里，新建一个**人格**，把包里 `bridge` 文件夹中的 `persona_prompt.txt` 全文粘进去。这一步决定她说话像不像莫妮卡，别跳。
4. 回到 Bifrost，「桥接器」→「启动桥接」→ 再点「测试一句」。

**弹出一句她的回复，就说明这条路通了。** 没弹出来就看提示里那句话，多半是 Key 没粘对。

### 第 7 步：把对话功能装进游戏

「游戏与汉化」→「安装子模组」→ 选第一项「官方内置的两个」→ 它会先列一张清单，看清楚再确认。

### 第 8 步：进游戏

双击你游戏文件夹里的 `DDLC.exe`。**以后每次玩都这样进，不用再开 Bifrost**，它只是搭环境用的。

第一次进会多等几秒（游戏在自己编译），之后对话里会多出「和莫妮卡聊聊天」「对莫妮卡说情话」这些选项。

装好先点一次「表情测试（AI 用）」，表情能换，就全齐了。

### 卡住了看这里

| 症状 | 怎么办 |
|---|---|
| 不知道哪一步没做对 | 回首页点「一键体检」，红的那项就是答案 |
| 「测试一句」报错 | 十有八九是 Key 没粘对，回第 6 步重来 |
| 下载总是断 | 「诊断」→「网络与端口检测」，看哪条通；或按第 3 步的手动下载办法 |
| 游戏里没有「和莫妮卡聊聊天」 | 第 7 步没做，或者做的时候游戏开着 |
| 想反悔、想退回去 | 「游戏与汉化」里有「卸载子模组」「备份存档」「备份整个游戏」。卸载只是把文件挪到旁边，随时能挪回来 |

---

### 其它常用操作（先走完上面八步再看）

| 我想…… | 点哪里 |
|---|---|
| 备份存档（换电脑、重装系统前） | 游戏与汉化 →「备份存档」 |
| 把整个游戏打包带走 | 游戏与汉化 →「备份整个游戏」 |
| 直接打开存档文件夹抄出来 | 游戏与汉化 →「打开存档文件夹」 |
| 装别人做的子模组 | 游戏与汉化 →「安装子模组」→ 选 zip 或文件夹 |
| 卸掉某个子模组 | 游戏与汉化 →「卸载子模组」→ 选它 |
| 装别人的礼物图片包 | 精灵包 → 选目录 →「预览」→「安装到 MAS」 |
| 换模型 / 换她的人格 | 都在 AstrBot 面板里改，Bifrost 这边不用动 |

---

## 装完之后，游戏里多了什么

- **能真的聊天**：在游戏里打字，回你的是大模型，不是你选的选项。多轮记忆也在，接着上一句聊得下去。
- **表情会跟着变**：她说什么情绪，立绘就换什么表情，不是一张脸站到底。
- **好感度是真的在涨**：说情话会加分，但加分走的是游戏原本那套规则——每天的上限、档位解锁照样生效，存档不会被弄坏。
- **不会卡**：等回复的时候画面照常动，她不会僵在那里。
- **想换人设、想换模型**：都在 AstrBot 面板里改，游戏这边一个字都不用动。
- **网络烂也能装**：下载会自己换线路重试，断了能接着下。

---

## 界面长这样

![首页](docs/ui-home.png)

首页只干一件事：体检。游戏、汉化、桥接、AstrBot 四盏灯全绿就不用管别的了。

![游戏与汉化](docs/ui-game.png)

所有跟游戏目录有关的操作都在第二页：装本体、装/卸子模组、备份存档、备份整个游戏、直接打开存档文件夹。

## 它怎么工作

![结构与代码地图](docs/structure.png)

一张图看完：上面是运行时链路（四跳），中间是 2994 行代码分成的六块（行号对应当前版本），下面是六个页签各自管什么。
改完代码如果行号变了，`Select-String '^# =====' Bifrost.py` 拿新行号，改 [docs/draw-structure.py](docs/draw-structure.py) 里那六张卡片的标题再跑一遍即可。

```
┌──────────────────────────┐
│ Monika After Story       │  Ren'Py / Python 2.7
│ 子模组 MonikaAstrBot      │  · 开线程发 HTTP，主线程轮询
│                          │  · 解析 emotion 字段 → 切换立绘
└────────────┬─────────────┘
             │ POST /api/mas/chat  (127.0.0.1:8765)
┌────────────▼─────────────┐
│ bridge (FastAPI)         │  Python 3
│ · session 隔离            │
│ · 抽 <emotion:xx> 标签     │
│ · 去 think 块 / Markdown  │
│ · 截断到 max_reply_chars  │
└────────────┬─────────────┘
             │ POST /api/v1/chat  (AstrBot Dashboard API)
┌────────────▼─────────────┐
│ AstrBot（你自己部署）      │
│ · 人格 prompt（莫妮卡）    │
│ · LLM Provider / 插件      │
│ · 多轮上下文               │
└──────────────────────────┘
```

桥接层只做协议转换，**不含任何模型调用逻辑**。想换成 OpenAI、Ollama、自建服务，
只要实现同样的 `/api/mas/chat` 契约即可，子模组一行都不用改。

### 桥接对 MAS 暴露的接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/mas/chat` | 入参 `{session_id, user_text, player_name}`，出参 `{text, emotion}` |
| GET | `/api/health` | 探活，返回桥接状态与 Key 是否配置 |
| POST | `/api/mas/clear` | 清空某个 session 的本地上下文 |
| GET | `/api/mas/session/{id}` | 查看该 session 的本地历史 |

## 为什么这么设计

现有的 MAS × AI 方案（见 [同类项目](#同类项目)）大多把 Key 写死在子模组里：换一家模型要改代码、人格和上下文散在补丁里、报错了只能看日志。
AstrBot 本来就是成熟的多平台 LLM 机器人框架——人格热改、多模型切换、插件生态、会话管理都是现成的。

所以本项目只做两件事：**把 MAS 和 AstrBot 之间的这段 HTTP 接起来**，再给不会配环境的人一把**能把桥搭起来的螺丝刀**。

## 适合谁

- 已经在玩 MAS，想让莫妮卡说点游戏原版以外的话
- 已经有（或愿意搭一个）AstrBot，手里有任意一家模型的 API
- 不想为了一个功能去改 rpy 代码、翻英文 wiki

---

## 手动路线（不想用 BIFROST 的人）

下面这些如果都用 BIFROST 点过一遍，可以跳过。适合想自己控制每一步、或者在非 Windows 环境折腾的人。

### 1. 装桥接

**省事版**：双击 `bridge/start-gui.bat`，点最左边的「一键安装」。它会做四件事，进度都写在日志里：

1. 用当前 Python 建 `bridge/.venv`
2. `pip install -r requirements.txt`（清华 → 阿里 → 官方源，依次回退）
3. 扫盘找 MAS 安装目录并写进配置
4. 问你一句，然后把两个子模组复制进 `game\Submods\`

**手动版**：

```bash
cd bridge
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      # Windows
# source .venv/bin/activate && pip install -r requirements.txt   # macOS / Linux
```

### 2. 配 AstrBot 侧

1. AstrBot **v4.30+**，Dashboard 可访问。
2. 面板里新建一个 **API Key**（scope 勾 `chat`）。
3. 建一个人格（Persona），把 [`bridge/persona_prompt.txt`](bridge/persona_prompt.txt) 贴进去。
   人格必须要求「回复第一行输出 `<emotion:xx>`」，表情才会跟着动。
4. 配好至少一个 LLM Provider，确认面板里能正常对话。

> AstrBot 的数据目录取决于**启动时的工作目录**：用实例根目录启动会读到空的 `data/`
> （表现为 API 401 或人格全丢），要用实例的 `core/` 作为工作目录启动，并使用实例自带的 `venv`。

### 3. 起桥接

```bash
copy config.example.json config.json     # 填 astrbot_base_url 与 astrbot_api_key
python -m uvicorn main:app --host 127.0.0.1 --port 8765
```

不想敲命令就双击 `bridge/start-gui.bat`，在图形控制台里点「自动检测·一键配置」→「启动桥接」。

> 密钥也可以不放文件：`set ASTRBOT_API_KEY=<你在面板生成的 Key>`，环境变量优先级高于 `config.json`。
> 没有 `config.json` 时会自动回退读 `config.example.json`（此时必须用环境变量给 Key）。
> 仓库里永远只有一个 `config.example.json`，你的真实 `config.json` 已被 `.gitignore` 拦住。

### 4. 装子模组

把 `submods/MonikaAstrBot` 与 `submods/MonikaSweetTalk` 复制到：

```
<DDLC 安装目录>\game\Submods\
```

最终路径形如 `...\game\Submods\MonikaAstrBot\MonikaAstrBot.rpy`。

## 主要配置项

`bridge/config.json`（模板见 `config.example.json`）：

| 字段 | 默认 | 说明 |
|---|---|---|
| `astrbot_base_url` | `http://127.0.0.1:6185` | AstrBot Dashboard 根地址 |
| `astrbot_api_key` | 空 | 面板生成的 API Key |
| `astrbot_username` | `monika_player` | 会话归属的用户名 |
| `port` | `8765` | 桥接监听端口 |
| `max_reply_chars` | `260` | 回复截断长度，MAS 对话框装不下太长 |
| `history_limit` | `8` | 桥接侧兜底记忆的轮数 |
| `enable_think_filter` | `true` | 丢掉模型的推理块 |
| `enable_emotion_parse` | `true` | 抽 `<emotion:xx>` 标签 |
| `mock_mode` | `false` | 联调用，不请求模型直接回固定文本 |

子模组自己的 `game/Submods/MonikaAstrBot/config.json` 只放桥接地址、超时和输入长度。

## 表情系统

这版 MAS 的立绘代号是「手臂编号 1-7 + 表情组」，表情组只有 18 个合法组合：

`eua eub euc eud eka ekc ekd esc esd hua hub hkb lka lkb lkc lkd dsc dsd`

像 `1huat`、`3huau` 之类拼法在这版里没有贴图，切换会失败（子模组会静默跳过，不会弹报错）。
完整对照表、改法、AI 侧的情绪词表见 [docs/emotion-codes.md](docs/emotion-codes.md)。

## 常见问题

**双击 Bifrost.exe 没反应 / 一闪就没**
先用命令行跑 `Bifrost.exe --selfcheck`，它会写一份 `selfcheck.txt` 在旁边，把里面内容发出来就能定位。

**「测试一句」报 HTTP Error 500**
500 不是桥接崩了，是桥接在替服务器转述一句拒绝。看提示里冒号后面的中文：
最常见的是 `astrbot_api_key 还没填` —— 去 AstrBot WebUI → 设置 → OpenAPI → 创建 API Key
（至少勾 `chat`，那串字符只显示一次），粘到「AstrBot」页签的 API Key 框，保存配置、重启桥接。
只是想让链路先跑通、不接 AstrBot：把 `mock_mode` 打开，桥接会回假消息。

**「下载安装 MAS 本体」卡住或报错**
282 MB 的包在你这条线路上很难一次下完（GitHub 的下载域名经常只通一半）。两条路：
① 让它自己续传——换源时会接着已下载的部分继续，不要关窗口；
② 更稳的办法是用浏览器手动到 MAS 官方 Releases 下载 `Monika_After_Story-<版本>-Mod-Dlx.zip`，
下载完点「从本地 zip 安装」，选中那个文件，剩下解压、定位、校验全自动。

**想装别人做的子模组**
「安装子模组」不只是装内置那两个：点开后有「选一个 zip」「选一个文件夹」两条路。
它会认得这三种打包方式——

```
游戏包/游戏版本/game/Submods/名字/*.rpy      ← 标准
名字/*.rpy                                   ← 直接把子模组文件夹压成 zip
任意壳/任意壳/.../game/Submods/名字/*.rpy    ← 套了几层目录也能找到
```

认出来之后会先列一份清单（名字、文件数、这个游戏里现在装没装），确认了才写盘。
没有 `.rpy` 的包会被拦下——那多半是纯素材包（spritepack），要去「精灵包」页签装，别装进 Submods。

**装了子模组后悔了**
「卸载子模组」不删文件，是把 `game\Submods\名字` 整体挪到 `<游戏目录>\_submods_removed\名字_时间戳\`。
挪出 game 目录，Ren'Py 就不会再加载它，游戏里那几项菜单会消失，存档完全不受影响。
想恢复：把那个文件夹从 `_submods_removed` 里挪回 `game\Submods\`，改回原名即可（`.rpyc` 会被重新编译）。

**怕弄坏，先备份哪个**
· **备份存档**：几 MB，只要 saves / 角色 / 礼物 / 子模组，日常够用。
· **备份整个游戏**：几百 MB，连本体和汉化一起打，换机器、重装系统前用。
两个都会跳过历次备份目录（`_cn_backup_*` / `_game_backup_*` / `_submods_removed`），不会越备越大。

**装完子模组，对话里没有「和莫妮卡聊聊天」**
先确认路径是 `game\Submods\MonikaAstrBot\MonikaAstrBot.rpy`（不是 `game\MonikaAstrBot\`）。
再确认点过「安装子模组」——这一步和装游戏本体是分开的两次操作。
最后删掉同目录的 `.rpyc` 让游戏重新编译（「安装子模组」会自动清，手动装的要自己删）。

**菜单里没有「和莫妮卡聊聊天」**
路径装错了，确认是 `game\Submods\MonikaAstrBot\` 而不是 `game\MonikaAstrBot\`；
删掉同目录的 `.rpyc` 让游戏重新编译。

**她说「我这边好像没接上」**
桥接没起，或端口不对。浏览器打开 `http://127.0.0.1:8765/api/health` 看状态。

**桥接报 403**
API Key 没勾 `chat` scope，或者 Key 填错了。

**桥接报 404**
`astrbot_base_url` 要填 Dashboard 的根地址（默认 6185），不是别的插件端口。

**回复一半就没了**
调小 `max_reply_chars`，并在人格提示词里限制字数。

**表情不动**
先跑 `表情测试（AI 用）` 看代号是否都有图，再确认人格里要求了输出 `<emotion:xx>`。

**图形控制台开不起来**
`.venv` 里的 Python 可能没有 Tcl/tk，用系统 Python 3.8+ 运行 `bridge_gui.py`；
`start-gui.bat` 会自动找带 tkinter 的 Python。

## 版本兼容

本项目不假设「最新版一定兼容」。以下是实际验证过的组合，其余版本可能可用但未测：

| 组件 | 验证版本 | 说明 |
|---|---|---|
| Monika After Story | 0.12.x | 子模组依赖其 Submod 机制与 `mas_gainAffection()` |
| AstrBot | v4.30+ | 依赖 Dashboard 的 `/api/v1/chat`，该接口非稳定公共 API，升级前请看其更新日志 |
| Python（桥接） | 3.8+ | 仅标准库 + fastapi/uvicorn/httpx |
| Python（部署器） | 3.10+（带 tkinter） | 打包成 exe 后目标机器无需 Python |

MAS 大版本会调整 `game/` 结构，AstrBot 大版本可能改接口路径。遇到「以前能用突然不行」，
先回来看这张表，再对照两边的 Release Notes。

## 隐私与仓库卫生

- 对话内容流向：`MAS → 本机桥接(8765) → 本机 AstrBot → 你配置的模型服务商`。
  用云端模型时内容会发给对应服务商，本项目自身不收集、不上传任何数据。
- 仓库里**不含**任何个人配置：`bridge/config.json`、`bifrost_config.json` 均在 `.gitignore` 中，只提供 `*.example.json`。
- 仓库里**不含**任何 Key / Token；文档中的示例一律写作占位符。
- 仓库里**不含**本机路径与用户名；文档统一使用 `<DDLC 安装目录>` 这类写法。

## 合规与免责

- 本项目为非官方第三方作品，与 Team Salvato、Monika After Story 团队均无隶属关系。
- 遵循 [Team Salvato IP Guidelines](https://teamsalvato.com/ip-guidelines)：永久免费、不托管原作资源、不替代原作；
  游戏内首次进入相关对话时会声明非官方身份并给出官方下载地址。
- 不含 DDLC 游戏本体与任何原版美术、音频资源，使用时请自备正版游戏与 MAS。
- 通过 AstrBot 的公开 HTTP API 通信，不包含、不修改其源代码。
- 好感度修改走 MAS 原生接口，但**修改存档仍有风险**，请自行备份 persistent。
- 本项目按「现状」提供，不附带担保；因使用导致的数据或存档问题由使用者自行承担。

详细的权利归属与边界见 [NOTICE.md](NOTICE.md)。

## License

代码部分以 [MIT](LICENSE) 发布；DDLC 及 MAS 相关内容的一切权利归其各自权利人所有，详见 [NOTICE.md](NOTICE.md)。

---

## 目录结构

```
Bifrost.exe              部署器（只随 Release 分发）
Bifrost.py               部署器源码，六页签全在这一个文件里
build_exe.ps1            把自己打成单文件 exe 的脚本
bridge/                  FastAPI 桥接 + tkinter 控制台
  main.py                对 MAS 暴露的接口与清洗逻辑
  bridge_gui.py          图形控制台
  config.example.json    配置模板
  persona_prompt.txt     莫妮卡人格提示词
submods/
  MonikaAstrBot/         AI 聊天 + 情绪驱动表情
  MonikaSweetTalk/       情话 → 原生好感度
docs/
  emotion-codes.md       立绘代号与情绪对照
  structure.png          结构图
```

## 从源码运行 / 自己打包

不想下载 exe，或者想改点东西：

```powershell
# 直接跑源码（需要 python.org 的 Python 3.10+，带 tcl/tk）
python Bifrost.py

# 打一个单文件 exe
.\build_exe.ps1
# 或者手动：
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Bifrost Bifrost.py
```

产物在 `dist\Bifrost.exe`，13 MB 左右，丢到项目根目录（和 `bridge` 同级）双击就能用，目标机器不用装 Python。

> 官方发布包（exe + 源码 + 文档，平铺同一层，带敏感信息体检与文档哈希校验）由作者在本机用一份未随仓库提供的打包脚本生成，
> 内容就是 [Releases](/releases/latest) 里那个 zip。想自己组一个同构的包，把上面打出的 exe 放进源码目录根即可。

## 同类项目

MAS 生态里「接大模型」这条路并非首创，下面把 GitHub 上能查到的都列了一遍
（数据抓于 2026-12-20，星标与更新时间会变）。放在这里是想说明各自的取舍，不是排名。

| 项目 | ★ | 语言 | 最近更新 | 形态 | 备注 |
|---|---:|---|---|---|---|
| [Rubiksman78/MonikA.I](https://github.com/Rubiksman78/MonikA.I) | 174 | Python | 2025-09 | MAS 子模组 | 这个方向最成熟的一个，AI 功能塞进游戏内 |
| [PiMaker/MonikAI](https://github.com/PiMaker/MonikAI) | 102 | C# | 2022-12 | 桌面程序 | 桌面桌宠，不碰 MAS |
| [doki-doki-ai-edition/Mod](https://github.com/doki-doki-ai-edition/Mod) | 73 | Ren'Py | 2024-12 | 独立 Mod | 整个 DDLC 的 AI 版，非 MAS |
| [Mon1-innovation/MAICA_ChatSubmod](https://github.com/Mon1-innovation/MAICA_ChatSubmod) | 67 | Python | 2026-12 | MAS 子模组 | 中文社区主力，配合 MAICA 服务端 |
| [Mon1-innovation/MAICA](https://github.com/Mon1-innovation/MAICA) | 65 | Python | 2026-12 | 独立框架 | LLM 驱动的「活角色」后端 |
| [Moemu/Muika-After-Story](https://github.com/Moemu/Muika-After-Story) | 13 | Python | 2026-12 | 独立框架 | 情绪状态机 chatbot，角色灵感来自 Monika |
| [Panghu1102/JYACS](https://github.com/Panghu1102/JYACS) | 8 | Ren'Py | 2026-10 | 子模组 | 同思路但对象是 Yuri |
| [HaoziZh/Monika.A.I](https://github.com/HaoziZh/Monika.A.I) | 3 | Python | 2026-08 | MAS 子模组 | MonikA.I 的衍生版 |
| [IkarosKurtz/DDLC-Worlds-Apart](https://github.com/IkarosKurtz/DDLC-Worlds-Apart) | 3 | Python | 2024-09 | 独立 Mod | 用 LLM 演 Dokis 人格，自由对话 |
| [SilkReyn/MAS-xttsClient](https://github.com/SilkReyn/MAS-xttsClient) | 3 | Ren'Py | 2024-05 | MAS 子模组 | 只做语音合成，不接 LLM |
| [Lowpexay/ddlc-monika-after-story-ai-chat](https://github.com/Lowpexay/ddlc-monika-after-story-ai-chat) | 2 | Ren'Py | 2025-10 | MAS 子模组 | 早期实验 |
| [Akrielz/monika_ddlc_llm](https://github.com/Akrielz/monika_ddlc_llm) | 1 | Python | 2025-05 | 实验 | 早期尝试 |
| [kyoyacchi/monika-chat](https://github.com/kyoyacchi/monika-chat) | 1 | JavaScript | 2026-12 | 网页 | 网页版陪聊 |
| [ImBrinn/monikaafterstory-ai-chat](https://github.com/ImBrinn/monikaafterstory-ai-chat) | 1 | Ren'Py | 2026-12 | MAS 子模组 | Gemini 驱动 |
| [zz-yura/Monika-Time-Expansion](https://github.com/zz-yura/Monika-Time-Expansion) | 1 | HTML | 2026-12 | 整合包 | 内容扩展，AI 只是附带 |
| [whosneksio/ddlc-raimaginedstory](https://github.com/whosneksio/ddlc-raimaginedstory) | 0 | Ren'Py | 2026-12 | 独立 Mod | 支持 OpenAI 兼容接口 / 本地 LLM |
| [Mike77154/Monika-AI-Agent-Database-DDLCoriented](https://github.com/Mike77154/Monika-AI-Agent-Database-DDLCoriented) | 0 | — | 2026-08 | 提示词库 | 不是程序，是给 LLM 用的资料 |
| [Ramazan804/MonikA.I](https://github.com/Ramazan804/MonikA.I) | 0 | Python | 2024-01 | Fork | MonikA.I 分支 |

### 本项目的位置

上表里绝大多数是**子模组内直连某一家模型**：Key 写死在本地，换模型要改代码，人格与上下文也散在补丁里。
本项目走的是另一条路——MAS 只发 HTTP，模型、人格、上下文、记忆全部交给 AstrBot：

- **模型随便换**：AstrBot 里想接 OpenAI、Claude、Gemini、Ollama、自建服务都行，游戏侧一行不改。
- **人格可热改**：改 `persona_prompt.txt` 即刻生效，不用重编译 rpy。
- **走 MAS 原生系统**：情绪标签驱动立绘切换，好感度调用 `mas_gainAffection()`，不绕过每日软上限。
- **带工程化外壳**：BIFROST 部署器（装游戏/汉化/精灵包/桥接/诊断）、一键安装、冒烟测试、镜像回退下载。

换句话说：他们多半是「给莫妮卡装个大脑」，我们是「给莫妮卡装个可以随时换大脑的插座」。
