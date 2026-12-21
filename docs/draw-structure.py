# -*- coding: utf-8 -*-
"""画 BIFROST 的结构与代码地图（确定性绘制，文字精确）。"""
import os
from PIL import Image, ImageDraw, ImageFont

W, H = 1840, 1440
BG = (246, 247, 250)
INK = (28, 32, 38)
GRAY = (100, 108, 120)
LINE = (222, 226, 233)

FONT = "C:/Windows/Fonts/msyh.ttc"
FONTB = "C:/Windows/Fonts/msyhbd.ttc"


def f(size, bold=False):
    return ImageFont.truetype(FONTB if bold else FONT, size)


img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)


def text(x, y, s, size=20, color=INK, bold=False, anchor="la"):
    d.text((x, y), s, font=f(size, bold), fill=color, anchor=anchor)


def card(x, y, w, h, title, sub, lines, accent, note="", ts=23):
    d.rounded_rectangle([x + 3, y + 4, x + w + 3, y + h + 4], 16, fill=(231, 234, 240))
    d.rounded_rectangle([x, y, x + w, y + h], 16, fill=(255, 255, 255), outline=LINE, width=2)
    d.rounded_rectangle([x, y, x + w, y + 10], 8, fill=accent)
    d.rectangle([x, y + 6, x + w, y + 10], fill=accent)
    text(x + 24, y + 22, title, ts, INK, True)
    yy = y + 22 + ts + 14
    if sub:
        text(x + 24, yy, sub, 19, accent, True)
        yy += 30
    for ln in lines:
        text(x + 24, yy, ln, 18, GRAY)
        yy += 26
    if note:
        d.line([x + 24, y + h - 44, x + w - 24, y + h - 44], fill=(235, 238, 243), width=1)
        text(x + 24, y + h - 32, note, 17, (126, 104, 58))


def arrow(x1, y, x2, color=(122, 130, 142)):
    d.line([x1, y, x2 - 14, y], fill=color, width=3)
    d.polygon([(x2, y), (x2 - 17, y - 8), (x2 - 17, y + 8)], fill=color)


# ---------------------------------------------------------------- 抬头
text(60, 42, "BIFROST · MAS × AstrBot 部署器　结构与代码地图", 40, INK, True)
text(62, 100, "Bifrost.py　单文件 Tk 程序　六页签　可打包成 12.9 MB 的单文件 exe", 21, GRAY)

# ---------------------------------------------------------------- ① 运行时
text(60, 156, "① 运行时链路：一次对话走完四跳", 26, INK, True)

by, bh, bw = 208, 234, 360
xs = [60, 513, 966, 1419]
blocks = [
    ("游戏本体 · DDLC.exe", "子模组 MonikaAstrBot.rpy", [
        "Ren'Py 2.7 / Python 2.7",
        "独立线程发请求，主线程只轮询",
        "回复慢只是等，画面不冻结",
        "解析 emotion → 切换立绘"],
     "POST /api/mas/chat", (46, 110, 190)),
    ("桥接服务 · FastAPI", "127.0.0.1:8765（本项目）", [
        "抽 <emotion:xx> 标签单独回传",
        "剥掉 think 块与 Markdown",
        "按 max_reply_chars 截断",
        "session 隔离，存本地上下文"],
     "POST /api/v1/chat", (22, 130, 118)),
    ("AstrBot · 你自己部署", "Dashboard API :6185", [
        "人格 prompt（写莫妮卡的）",
        "多轮上下文与记忆",
        "Provider / 插件生态",
        "Key 只存哈希，读不到明文"],
     "HTTPS → 你选的模型", (176, 106, 40)),
    ("LLM Provider", "用哪家都行", [
        "OpenAI · Claude · Gemini",
        "本地 Ollama / 自建服务",
        "换模型＝改 AstrBot 配置",
        "游戏侧一行代码不动"],
     "换后端只换这一格", (120, 70, 160)),
]
for i, (t, s, ls, note, c) in enumerate(blocks):
    card(xs[i], by, bw, bh, t, s, ls, c, note=note)

# 箭头
mid = by + 96
arrow(xs[0] + bw, mid, xs[1])
arrow(xs[1] + bw, mid, xs[2])
arrow(xs[2] + bw, mid, xs[3])

text(62, by + bh + 14, "桥接层只做协议转换，不含任何模型调用——想换后端等于换插座，不用动墙。", 19, (70, 78, 90))

# ---------------------------------------------------------------- ② 代码地图
text(60, 500, "② 代码地图：2994 行分成六块", 26, INK, True)

cards = [
    ("基础与网络　61–314 行", "下载为什么不用等一晚上", [
        "app_dir · find_bridge_dir · load_cfg · save_cfg",
        "to_int · port_open · http_json（把 detail 透出来）",
        "_mirror_variants · fetch_json_any（镜像优先）",
        "download_file（Range 续传 + 慢速看门狗）"],
     "换源不删半成品，断了下一次接着下", (46, 110, 190)),
    ("MAS 探测与装子模组　315–681 行", "装前先列清单，确认才写盘", [
        "is_mas_dir · mas_roots · find_mas · mas_stats",
        "submod_state · submod_source（装没装、源在哪）",
        "submod_scan（嗅探三种打包结构）",
        "install_submod_items · install_submods（清 .rpyc）",
        "ask_choice（模态选择框）"],
     "旧版整目录备份成 *_bak_时间戳，不碰存档", (34, 118, 96)),
    ("AstrBot 探测与桥接控制　682–928 行", "找不到也能自己定位", [
        "guess_astrbot_root · find_instances",
        "read_dashboard_port · read_key_hint（只读前缀）",
        "class Bridge：ready · deps_ok · start · stop",
        "host_python · run_stream（NO_WINDOW 不出黑框）"],
     "端口从配置文件里读，不猜、不写死 6185", (24, 108, 142)),
    ("精灵包 · 备份 · 卸载　929–1152 行", "装错要能退回来", [
        "spritepack_scan · spritepack_category · spritepack_install",
        "backup_mas（存档 / 角色 / 礼物 / 子模组）",
        "backup_game_full（整包，跳过历次备份）",
        "installed_submods · uninstall_submods（可还原）",
        "mas_saves_dirs（game/saves 与 saves 都认）"],
     "卸载＝挪走不是删除；备份不会把上次备份再打进去", (158, 58, 96)),
    ("汉化与本体下载　1153–1509 行", "换 rpa，不是换张图", [
        "cn_state · latest_cn_patch · install_cn_patch",
        "mas_release · mas_bundle_assets（认 dlx / mod）",
        "merge_into_game · install_mas_bundle",
        "unpack_bundle（坏包检测 + 本地 zip 安装）",
        "cn_snapshot · cn_diff（合并后校验中文在不在）"],
     "纯 Mod 只合并、不新建，只备份被覆盖的旧文件", (150, 96, 30)),
    ("主界面　1510–2954 行", "六个页签，一套状态机", [
        "apply_ddlc_theme · ddlc_font · style_text（粉白皮）",
        "class BifrostApp：6 个页签 + 29 个 on_*",
        "on_install_submods / on_uninstall_submods",
        "on_backup / on_backup_full / on_open_saves",
        "on_test（先查 key 再发请求，不再裸抛 500）"],
     "所有操作写进同一条 2500 行上限的滚动日志", (110, 70, 160)),
]

cw, ch = 556, 292
for i, (t, s, ls, note, c) in enumerate(cards):
    x = 60 + (i % 3) * (cw + 26)
    y = 546 + (i // 3) * (ch + 22)
    card(x, y, cw, ch, t, s, ls, c, note=note, ts=22)

# ---------------------------------------------------------------- ③ UI
uy = 546 + 2 * ch + 22 + 24
text(60, uy, "③ 界面：BifrostApp 类（1602–2954 行）把上面六块装进六个页签", 26, INK, True)

tabs = [
    ("首页", "一键体检\n四个状态灯"),
    ("游戏与汉化", "装本体 / 装补丁\n装·卸子模组 / 备份"),
    ("桥接器", "切目录 / 装依赖\n启停 / 探活 / 测试"),
    ("AstrBot", "扫盘探测\n启停 / 读端口"),
    ("精灵包", "扫描分类\n预演 / 安装"),
    ("诊断", "网络测速\n导出报告"),
]
tw = 272
for i, (t, s) in enumerate(tabs):
    x = 60 + i * (tw + 22)
    ty = uy + 40
    d.rounded_rectangle([x, ty, x + tw, ty + 100], 14, fill=(255, 255, 255), outline=LINE, width=2)
    d.rounded_rectangle([x, ty, x + tw, ty + 8], 8, fill=(46, 110, 190))
    d.rectangle([x, ty + 4, x + tw, ty + 8], fill=(46, 110, 190))
    text(x + tw / 2, ty + 24, t, 22, INK, True, anchor="ma")
    text(x + tw / 2, ty + 58, s, 17, GRAY, anchor="ma")

text(62, uy + 160, "共享一条 2500 行的滚动日志：所有页签的操作都写进同一处，出问题只看一个地方。", 19, (70, 78, 90))

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "structure.png")
os.makedirs(os.path.dirname(out), exist_ok=True)
img.save(out, "PNG")
print("saved", out, os.path.getsize(out))

