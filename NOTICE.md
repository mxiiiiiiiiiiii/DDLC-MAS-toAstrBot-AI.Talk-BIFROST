# NOTICE

本仓库是**非官方、非营利的第三方整合项目**，用于把大语言模型的对话能力接入
Monika After Story（下称 MAS）。以下权利归属与使用边界请在使用前确认。

## 一、第三方作品与权利归属

| 名称 | 权利归属 | 本仓库的关系 |
|---|---|---|
| Doki Doki Literature Club! / DDLC Plus | Team Salvato | 仅作为讨论与适配对象，**不包含**任何游戏文件、立绘、CG、音频、剧本 |
| Monika After Story | MAS 开发团队 | 仅通过其公开的子模组（Submod）机制与存档 API 交互，**不包含**其源码或美术资源 |
| AstrBot | AstrBot 项目及其贡献者 | 仅通过其公开的 HTTP API 调用，**不包含**其源码 |
| 中文汉化补丁（`chs*.rpa`） | 对应汉化补丁的社区作者 | 本仓库**不托管、不二次分发**，仅在用户主动操作时指向其公开的发布页 |

以上名称与标识归各自权利人所有。本项目使用这些名称仅用于说明适配对象，
不表示任何形式的认可、授权或关联。

## 二、遵守 Team Salvato 的 IP Guidelines

DDLC 的同人作品受 Team Salvato 的
[IP Guidelines](https://teamsalvato.com/ip-guidelines) 约束。本项目按以下原则设计：

1. **永久免费**。本仓库及其产物不以任何形式售卖或商业化，不设付费解锁，不内置捐赠入口。
2. **不托管原作资源**。仓库内没有任何 DDLC / MAS 的游戏文件、立绘、音频、剧本；
   玩家需使用自己电脑上已安装的副本。
3. **不替代原作**。本项目是 MAS 的扩展，不能脱离原版 DDLC 与 MAS 独立运行，
   也不提供任何可绕过原作通关流程的内容。
4. **游戏内声明**。使用本项目后，游戏内首次进入相关对话时会提示：这是非官方粉丝作品，
   与 Team Salvato 无关，并给出官方下载地址 <https://ddlc.moe>。

MAS 本体及其子模组的授权条件以其官方仓库声明的许可为准，本项目不做转述。

## 三、使用要求

1. 你必须自行合法拥有 Doki Doki Literature Club! 与 Monika After Story。
2. 本项目不分发、不托管、不代为获取任何游戏本体文件。启动器中的下载功能直接指向
   MAS 官方发布页，是否下载由你自行决定，并自行确认合规性。
3. 本项目不包含任何 MAS 立绘资源；表情切换调用的是你本地已安装的 MAS 已有立绘。
4. 对话内容会经过你自行部署的 AstrBot 与所选模型服务商，请遵守对应服务商的使用条款
   与当地法律法规。

## 四、关于存档

`MonikaSweetTalk` 的调试菜单可直接设置好感度，会写入 MAS 的 persistent 数据。
它调用的是 MAS 原生接口（`mas_gainAffection` / `_set_aff`），但异常退出仍可能损坏存档。

**使用前请自行备份** persistent 文件：

- Windows：`%APPDATA%\RenPy\Monika After Story\`
- 启动器「游戏与汉化 → 备份存档」也提供打包备份（saves / 角色 / 礼物 / 子模组）

## 五、本仓库不包含的内容

为避免误解，明确列出：

- 不含任何个人配置文件（`bridge/config.json`、`launcher_config.json` 已列入 `.gitignore`）
- 不含任何 API Key、Token、账号密码；所有密钥由使用者自行配置，建议用环境变量
- 不含本机路径、用户名、机器名等环境信息；文档中的路径一律写作 `<DDLC 安装目录>` 等形式
- 不含打包产物（`MASLauncher.exe`、`dist/`、`build/`），二进制仅通过 Releases 分发

## 六、免责

本项目按「现状」提供，不附带任何明示或默示担保。因使用本项目导致的存档损坏、
数据丢失、账号或服务被封禁等问题，由使用者自行承担。
