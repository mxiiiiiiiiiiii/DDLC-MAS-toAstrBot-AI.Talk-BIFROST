# MonikaAstrBot

让 MAS 里的莫妮卡接上 AstrBot 的大脑：在游戏里直接打字聊天，回复由你自己配置的人格和模型生成，
并且**情绪会同步到立绘**。

> 需要先跑起来 [bridge](../../bridge/)（默认 `127.0.0.1:8765`），否则她只会说“我这边好像没接上”。

## 安装

1. 关掉游戏。
2. 把本目录整个复制到 `<MAS 根目录>\game\Submods\`，最终路径：

   ```
   ...\game\Submods\MonikaAstrBot\MonikaAstrBot.rpy
   ```

3. 把 `config.example.json` 复制成 `config.json`，按需改地址。
4. 启动游戏，等它自动编译出 `.rpyc`（第一次可能慢几秒）。

> 必须是 `game\Submods\MonikaAstrBot\`，装成 `game\MonikaAstrBot\` 菜单里不会出现。

## 用法

对话 → 提问，会多出四项：

| 菜单 | 作用 |
|---|---|
| 和莫妮卡聊聊天 | 进入 AI 聊天，回车结束 |
| 忘掉刚才聊的 | 换一个 session，清空上下文 |
| AI 聊天设置 | 临时改桥接地址、看当前配置 |
| 表情测试（AI 用） | 调试项：把映射表里的代号逐条试一遍，报出没贴图的 |

聊天时输入框直接打字，她会等你打完再回。回复慢是等模型，画面不会卡。

## 情绪 → 表情

桥接会把 AI 的 `<emotion:xx>` 抽成 `emotion` 字段返回，子模组在台词出来之前切换立绘：

- 只认 MAS 合法的 18 个表情组（`eua eub euc eud eka ekc ekd esc esd hua hub hkb lka lkb lkc lkd dsc dsd`）
- 中文、英文情绪词都能认，认不出的退回常态，不会卡在上一张脸上
- 切换失败静默跳过，不弹报错、不打断对话
- 缺陷词会记进 `persistent.mas_ab_emo_unknown`，方便补表

完整对照见 [docs/emotion-codes.md](../../docs/emotion-codes.md)。

## config.json

| 字段 | 默认 | 说明 |
|---|---|---|
| `bridge_url` | `http://127.0.0.1:8765/api/mas/chat` | 桥接地址 |
| `timeout` | `150` | 单次等待秒数 |
| `input_length` | `200` | 单次输入字数上限 |

改完重启游戏生效。游戏内“AI 聊天设置”改的地址存在存档里，优先级低于这里的 `config.json`。

## 排错

**菜单里没有这几项**
路径装错了；或旧的 `.rpyc` 没更新——删掉同目录 `.rpyc` 重启。

**她说“我这边好像没接上”**
桥接没起 / 端口不对：浏览器打开 `http://127.0.0.1:8765/api/health`。

**回复一半就断**
桥接的 `max_reply_chars` 调小（200 左右），同时在人格提示词里限制字数。

**游戏里报 KeyError / 插值错误**
部分汉化版 MAS 改过 `game/definitions.rpy` 的文本 Formatter，会把文本里的 `[Errno 10061]`
当成插值字段。本子模组已把所有对外文本过一遍清洗函数（半角 `[ ] { }` 转全角），
如果你自己加台词，记得也走清洗函数或避免混用 `%` 与方括号。

## 隐私

对话经：MAS → 本机桥接 → 本机 AstrBot → 你配置的模型服务商。
本子模组不收集、不上传任何数据；会话记忆保存在桥接的 `data/` 目录。
