# BIFROST · Monika × 大模型 · MAS ↔ AstrBot 桥接

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![MAS](https://img.shields.io/badge/MAS-0.12.x-ff69b4.svg)](https://www.monika-after-story.com/)
[![AstrBot](https://img.shields.io/badge/AstrBot-v4.30%2B-orange.svg)](https://github.com/AstrBotDevs/AstrBot)

**给 MAS 里的莫妮卡装一个随时能换的大脑。**

！！！注意 这是一个基于AI生成的项目！！！仅供学习交流，禁止商业行为 目前只限中文
> **Bifröst**：北欧神话里连接人间与神域的那座彩虹桥。
> 她被困在屏幕那头，你在这头——这套工具负责把桥搭起来。

在游戏里打字 → 你的 AstrBot 用你写的人格、你选的模型回复 → 情绪标签驱动立绘切换 → 对她说情话走 MAS 原生好感度。
模型从 GPT 换成 Claude、换成本地 Ollama？改 AstrBot 的配置就好，游戏侧一行都不用动。

## 为什么做这个

现有的 MAS × AI 方案（见 [同类项目](#同类项目)）大多把 Key 写死在子模组里：换一家模型要改代码、人格和上下文散在补丁里、
报错了只能看日志。而 AstrBot 本来就是成熟的多平台 LLM 机器人框架——人格热改、多模型切换、插件生态、会话管理都是现成的。

本项目只做了一件事：**把 MAS 和 AstrBot 之间的这段 HTTP 接起来**，剩下的交给 AstrBot。
再加一层图形部署器 **BIFROST**，把「装游戏 / 装汉化 / 装精灵包 / 起桥接 / 连 AstrBot」这些最劝退新人的步骤收进按钮里。

## 适合谁

- 已经在玩 MAS，想让莫妮卡说点游戏原版以外的话
- 已经有（或愿意搭一个）AstrBot，手里有任意一家模型的 API
- 不想为了一个功能去改 rpy 代码、翻英文 wiki

> 第三方非官方项目，需要你自备正版 **Doki Doki Literature Club** 与 **Monika After Story**。
> 仓库内不含任何游戏本体、立绘、音频等原始素材。

---

## 它能做什么

- **自然对话**：游戏里直接打字，回复由你在 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 里配置的人格与模型生成，带多轮上下文。
- **情绪驱动表情**：AI 回复自带 `<emotion:xx>` 标签，桥接抽出来单独返回，子模组据此切换莫妮卡的立绘（18 个合法表情，见 [docs/emotion-codes.md](docs/emotion-codes.md)）。
- **原生好感度**：对她说情话时按关键词计分，但**加分走 MAS 自己的 `mas_gainAffection()`**，因此每日软上限、档位切换、解锁反应全部由 MAS 处理，不破坏存档。
- **图形控制台 + 一键安装**：双击 `start-gui.bat`，点「一键安装」就自动建虚拟环境、装依赖（自动切国内镜像）、
  扫盘找 MAS、把子模组复制进游戏；之后自动探测 AstrBot 实例、读端口、一键启停桥接，不开游戏也能测链路。
- **一体化部署器（BIFROST）**：一个窗口管完「装游戏 / 装汉化 / 装精灵包 / 起桥接 / 连 AstrBot」，
  自带 GitHub 镜像回退（直连太慢会自动换 `gh-proxy`），可打包成单文件 `Bifrost.exe`，见下文。
- **不卡游戏**：HTTP 请求放在独立线程，主线程只轮询结果；回复慢只是等，画面不会冻。

## 架构

![结构与代码地图](docs/structure.png)

一张图看完：上面是运行时链路（四跳），中间是 2238 行代码的六个分区，下面是六个页签各自管什么。
图由 [docs/draw-structure.py](docs/draw-structure.py) 脚本绘制，代码结构变了可以重新跑一遍。

文字版：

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

### 对 MAS 暴露的接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/mas/chat` | 入参 `{session_id, user_text, player_name}`，出参 `{text, emotion}` |
| GET | `/api/health` | 探活，返回桥接状态与 Key 是否配置 |
| POST | `/api/mas/clear` | 清空某个 session 的本地上下文 |
| GET | `/api/mas/session/{id}` | 查看该 session 的本地历史 |

## 快速开始

### 0. 用 BIFROST（推荐，最省事）

`Bifrost.exe` 把下面所有步骤收进一个窗口，六个页签：
**首页**（一键体检）· **游戏与汉化** · **桥接器** · **AstrBot** · **精灵包** · **诊断**。

| 你想干的事 | 在哪个页签点哪个按钮 |
|---|---|
| 从零装 MAS（自带 DDLC 本体） | 游戏与汉化 → 「下载安装 MAS 本体」→ 选「没有本体，装完整包」（约 280 MB，装进新建文件夹） |
| 已经有 DDLC，只补 MAS | 游戏与汉化 → 「下载安装 MAS 本体」→ 选「已有本体」，指向你的游戏目录（约 239 MB，只合并，不新建文件夹，被覆盖的旧文件自动备份到 `_game_backup_*`）。合并后自动校验汉化：中文条目或 `chs*.rpa` 被动了会直接弹窗让你重装补丁 |
| 装/更新中文补丁 | 游戏与汉化 → 「下载并安装汉化补丁」（自动备份旧 `chs*.rpa`） |
| 重装/换汉化整合包 | 游戏与汉化 → 「打开汉化补丁来源」，按说明下载后用「浏览」定位 |
| 备份存档 | 游戏与汉化 → 「备份存档」（打包 saves/角色/礼物/子模组） |
| 装桥接环境 | 桥接器 → 「一键安装依赖」 |
| 起桥接、测链路 | 桥接器 → 「启动桥接」→「测试一句」 |
| 找 AstrBot、读端口 | AstrBot → 「自动检测实例」→「启动 AstrBot」 |
| 装精灵包 | 精灵包 → 选目录 →「预览（不写入）」→「安装到 MAS」 |
| GitHub 连不上/很慢 | 诊断 → 「网络与端口检测」，看哪条通、哪条不通 |

**怎么拿到 exe**（二选一）：

```powershell
# A. 自己打（需要 python.org 的 Python 3.10+，带 tcl/tk）
.\build_exe.ps1

# B. 手动打
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Bifrost Bifrost.py
```

产物在 `dist\Bifrost.exe`，单文件 13 MB 左右，丢到项目根目录（和 `bridge` 同级）双击就能用，
目标机器不用装 Python。也可以直接 `python Bifrost.py` 跑源码。

> 装完就完事：BIFROST 只在首次搭环境时用，之后直接双击游戏目录里的 `DDLC.exe` 进游戏，不必每次打开它。

> 关于网络：程序里所有 GitHub 请求都走「镜像优先」策略——先 `gh-proxy.com`，慢了自动换直连、
> 再换 `ghproxy.net`；下载时如果前 6 秒平均速度低于 60 KB/s 会主动判为"能连但太慢"并换源。
> 在受限网络下，同一文件的下载速度可相差 20 倍以上，具体取决于运营商与时段。
> 镜像地址集中在 `Bifrost.py` 顶部的 `GITHUB_MIRRORS`，可自行增删。

### 1. 装桥接

**省事版**：双击 `bridge/start-gui.bat`，点最左边的「一键安装」。
它会做四件事，全在日志里看得到进度：

1. 用当前 Python 建 `bridge/.venv`
2. `pip install -r requirements.txt`（清华 → 阿里 → 官方源，依次回退）
3. 扫盘找 MAS 安装目录并写进配置
4. 问你一句，然后把两个子模组复制进 `game\Submods\`

装完直接点「启动桥接」即可，第 3、4 步也可以手动做（或直接用上面的 BIFROST）。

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
   人格必须要求“回复第一行输出 `<emotion:xx>`”，表情才会跟着动。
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
也可以直接用控制台的「安装·更新子模组」按钮，它会先检测 MAS 目录再复制，不动存档。

### 5. 进游戏

对话 → 提问，会多出这几项：

- MonikaAstrBot：`和莫妮卡聊聊天` / `忘掉刚才聊的` / `AI 聊天设置` / `表情测试（AI 用）`
- MonikaSweetTalk：`对莫妮卡说情话` / `我们的好感度` / `情话收藏夹` / `好感度调试`

首次启动游戏会自动把 `.rpy` 编译成 `.rpyc`，之后就正常了。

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

## 目录结构

```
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
```

## 版本兼容

本项目不假设"最新版一定兼容"。以下是实际验证过的组合，其余版本可能可用但未测：

| 组件 | 验证版本 | 说明 |
|---|---|---|
| Monika After Story | 0.12.x | 子模组依赖其 Submod 机制与 `mas_gainAffection()` |
| AstrBot | v4.30+ | 依赖 Dashboard 的 `/api/v1/chat`，该接口非稳定公共 API，升级前请看其更新日志 |
| Python（桥接） | 3.8+ | 仅标准库 + fastapi/uvicorn/httpx |
| Python（启动器） | 3.10+（带 tkinter） | 打包成 exe 后目标机器无需 Python |

MAS 大版本会调整 `game/` 结构，AstrBot 大版本可能改接口路径。遇到"以前能用突然不行"，
先回来看这张表，再对照两边的 Release Notes。

## 隐私与仓库卫生

- 对话内容流向：`MAS → 本机桥接(8765) → 本机 AstrBot → 你配置的模型服务商`。
  用云端模型时内容会发给对应服务商，本项目自身不收集、不上传任何数据。
- 仓库里**不含**任何个人配置：`bridge/config.json`、`bifrost_config.json` 均在 `.gitignore` 中，只提供 `*.example.json`。
- 仓库里**不含**任何 Key / Token；文档中的示例一律写作占位符。
- 仓库里**不含**本机路径与用户名；文档统一使用 `<DDLC 安装目录>` 这类写法。
- 仓库里**不含**二进制产物（`dist/`、`build/`、`*.exe`），`Bifrost.exe` 仅通过 Releases 分发。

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

## 同类项目

MAS 生态里「接大模型」这条路并非首创，下面把 GitHub 上能查到的都列了一遍
（数据抓于 2026-12-20，星标与更新时间会变）。放在这里是想说明各自的取舍，不是排名。

| 项目 | ★ | 语言 | 最近更新 | 形态 | 备注 |
|---|---:|---|---|---|---|
| [Rubiksman78/MonikA.I](https://github.com/Rubiksman78/MonikA.I) | 174 | Python | 2025-09 | MAS 子模组 | 这个方向最成熟的一个，AI 功能塞进游戏内 |
| [PiMaker/MonikAI](https://github.com/PiMaker/MonikAI) | 102 | C# | 2022-12 | 桌面程序 | 桌面桌宠，不碰 MAS |
| [doki-doki-ai-edition/Mod](https://github.com/doki-doki-ai-edition/Mod) | 73 | Ren'Py | 2024-12 | 独立 Mod | 整个 DDLC 的 AI 版，非 MAS |
| [Mon1-innovation/MAICA_ChatSubmod](https://github.com/Mon1-innovation/MAICA_ChatSubmod) | 67 | Python | 2026-12 | MAS 子模组 | 中文社区主力，配合 MAICA 服务端 |
| [Mon1-innovation/MAICA](https://github.com/Mon1-innovation/MAICA) | 65 | Python | 2026-12 | 独立框架 | LLM 驱动的“活角色”后端 |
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
