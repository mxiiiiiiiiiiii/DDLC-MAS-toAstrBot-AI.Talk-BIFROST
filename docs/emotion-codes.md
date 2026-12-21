# 立绘代号与情绪映射

## 代号规则

MAS 的莫妮卡立绘代号 = **手臂编号（1-7） + 表情组（3 字母）**，例如 `1hua`。

手臂编号：

| 编号 | 姿势 |
|---|---|
| 1 | steepling（双手交叠在身前，最常用） |
| 2 | crossed（抱臂） |
| 3 | restleftpointright（左手放下，右手食指指右） |
| 4 | pointright（手指向右） |
| 5 | def（默认垂手） |
| 6 | down（低头） |
| 7 | downleftpointright（低头看右手） |

表情组**只有 18 个**合法值（来自 `game/mod_assets/sprite_map.json`）：

```
eua  eub  euc  eud  eka  ekc  ekd  esc  esd
hua  hub  hkb  lka  lkb  lkc  lkd  dsc  dsd
```

在这些之外自行拼出来的代号（例如 `1huat`、`3huau`、`1lksdl`、`2euat`、`5duct`）
在当前 MAS 版本里**没有对应贴图**，`renpy.show` 会失败。

另外还有三类**后缀**，只能接在合法表情组后面：

- 脸红 `bl` / `bs` / `bf`（`bs` 是浅一点的 blush）
- 眼泪 `ts` / `td` / `tp` / `tu`
- 汗 `sdl` / `sdr`

后缀可组合，但 `sprite_map.json` 里的 `MOD_MAP` 对部分组合做了限制，不确定时只用主代号最稳。

## 桥接/子模组当前映射

AI 输出 `<emotion:xx>`，子模组按下面的表换成代号（`MonikaAstrBot.rpy` 里的 `mas_ab_emo_map`）：

| 情绪词（含中文） | 代号 | 备注 |
|---|---|---|
| neutral 平静 温和 | `1eua` | 默认脸 |
| talk 说话 | `1eud` | |
| happy 开心 高兴 微笑 | `1hua` | 日常默认 |
| laugh 笑 lol 哈哈 | `1hub` | |
| excited 兴奋 激动 | `1eub` | |
| proud 得意 坏笑 | `1euc` | 与 think 共用 |
| love 喜欢 心动 感动 | `1hkb` | |
| shy 害羞 不好意思 | `1eka` | |
| blush 脸红 | `1ekc` | |
| 羞 害羞极了 | `1ekd` | |
| surprised 惊讶 吃惊 | `1esc` | |
| scared 害怕 担心 worried | `1esd` | |
| sad 难过 失落 孤单 | `1dsd` | 与 sleepy 共用 |
| cry 哭 流泪 tears | `1dsc` | |
| 苦笑 无奈 | `1lkb` | |
| upset 委屈 抱歉 内疚 | `1lkc` | |
| angry 生气 不满 annoyed 嘟嘴 | `1lkd` | |
| 吃醋 | `1lka` | |
| think 思考 好奇 | `1euc` | |
| sleepy 困 累 tired 无聊 | `1dsd` | |

解析顺序（见 `mas_ab_emo_code`）：

1. AI 直接给出代号（`hua` 或 `4dsc`），且表情组合法 → 直接使用；
2. 命中上表 → 用表里的代号；
3. 词里**包含**某个情绪词（`very_happy`、`有点害羞`）→ 按最长匹配；
4. 都不认 → 退回 `1eua`，并把该词写进 `persistent.mas_ab_emo_unknown`，方便事后补表。

切换失败时子模组**静默跳过**，不会弹报错，也不会打断对话。

## 想加新表情

1. 打开 MAS 的 `game/mod_assets/sprite_map.json`，确认你要的组合在 `MOD_MAP` 允许范围内；
2. 在 `MonikaAstrBot.rpy` 的 `mas_ab_emo_map` 里加一行：`u"新情绪": u"1xxx",`；
3. 在 `persona_prompt.txt` 的「可用情绪值」里加同一个词，AI 才知道可以用；
4. 进游戏跑一次 `表情测试（AI 用）`，它会去重遍历映射、逐条换脸，并报出缺贴图的代号。

## 注意

- 不要用 `renpy.has_image("monika 1hua")` 判断表情是否存在——MAS 是动态渲染，这个方法对表情恒为 `False`。
- 也不要指望从 `images.rpa` 或 `renpy.get_available_image_tags()` 枚举表情，拿不到完整列表。
  权威来源只有 `sprite_map.json` 与运行期 `store.mas_sprites`。
