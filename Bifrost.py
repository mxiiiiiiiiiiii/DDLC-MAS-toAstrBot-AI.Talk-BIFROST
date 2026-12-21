# -*- coding: utf-8 -*-
"""
BIFROST  ·  MAS 一体化部署器
=============================
彩虹桥：把 MAS 里的莫妮卡，接到你自己的大模型。
一个窗口里管完：游戏与汉化 / 桥接器 / AstrBot / 精灵包 / 诊断。

名字的由来
----------
北欧神话里，Bifröst 是连接人间与神域的唯一通道。
她在那头，你在这头，这套工具负责把桥搭起来。

设计原则
--------
* 不内置任何私密信息（API Key、QQ 号、本机绝对路径只存本地 bifrost_config.json）。
* 所有写操作（装补丁、装精灵包、备份）先备份、后落盘、留清单，可回滚。
* 网络全部支持镜像回退：GitHub 直连不通就自动换 gh-proxy 等。

命令行参数
----------
    Bifrost.exe             正常启动图形界面
    Bifrost.exe --selfcheck 只建界面后退出（自动测试用，不弹窗）
"""

import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
except ImportError:
    print("这个 Python 没带 tkinter，换官方 Python 3.10+ 并勾选 tcl/tk")
    raise SystemExit(1)

APP_NAME = "BIFROST · MAS 一体化部署器"
APP_VER = "0.17.1224"

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
DETACHED = 0x00000008 if sys.platform == "win32" else 0
LOG_LIMIT = 2500

SKIP_DIRS = {"$recycle.bin", "system volume information", "windows", "appdata",
             "node_modules", ".git", "__pycache__", "steamlibrary", "lib", "renpy"}


# ====================================================================== 路径

def app_dir():
    """exe 所在目录；脚本运行时是脚本目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


BASE = app_dir()
CFG_PATH = os.path.join(BASE, "bifrost_config.json")
CFG_PATH_OLD = os.path.join(BASE, "launcher_config.json")   # 旧名，兼容老用户


def find_bridge_dir():
    """
    找桥接源码目录（含 main.py + requirements.txt 的那层）。
    多个候选时优先用「已经建好 .venv」的那个，避免重复安装依赖。
    """
    cands = [
        os.path.join(BASE, "bridge"),
        BASE,
        os.path.join(BASE, "..", "bridge"),
        os.path.join(BASE, "..", "mas-llm-bridge"),
        os.path.join(BASE, "..", "mas-astrbot-bridge", "bridge"),
    ]
    valid, seen = [], set()
    for c in cands:
        c = os.path.abspath(c)
        if c in seen:
            continue
        seen.add(c)
        if (os.path.isfile(os.path.join(c, "main.py"))
                and os.path.isfile(os.path.join(c, "requirements.txt"))):
            valid.append(c)
    for c in valid:
        if os.path.isfile(os.path.join(c, ".venv", "Scripts", "python.exe")):
            return c
    if valid:
        return valid[0]
    return os.path.abspath(os.path.join(BASE, "bridge"))


DEFAULT_CFG = {
    "mas_root": "",
    "bridge_dir": "",
    "astrbot_root": "",
    "astrbot_base_url": "http://127.0.0.1:6185",
    "astrbot_api_key": "",
    "astrbot_username": "monika_player",
    "port": 8765,
    "max_reply_chars": 260,
    "history_limit": 8,
    "spritepack_src": "",
}


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    # 新文件名不存在、但旧名（v1.0 的 launcher_config.json）在，就直接接着用旧的
    src = CFG_PATH
    if not os.path.isfile(src) and os.path.isfile(CFG_PATH_OLD):
        src = CFG_PATH_OLD
    if os.path.isfile(src):
        try:
            with io.open(src, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in DEFAULT_CFG})
        except Exception:
            pass
    if not cfg.get("bridge_dir"):
        cfg["bridge_dir"] = find_bridge_dir()
    return cfg


def save_cfg(cfg):
    data = {k: cfg.get(k, DEFAULT_CFG[k]) for k in DEFAULT_CFG}
    with io.open(CFG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ====================================================================== 小工具

def to_int(value, default):
    try:
        s = str(value).strip()
        return int(s) if s else default
    except Exception:
        return default


def port_open(port, host="127.0.0.1", timeout=0.5):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect((host, int(port)))
        return True
    except Exception:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass


def http_json(url, payload=None, timeout=8):
    data = None
    headers = {"Content-Type": "application/json", "User-Agent": "Bifrost"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urlrequest.Request(url, data=data, headers=headers)
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urlrequest.HTTPError as exc:
        # 服务端把真正的原因写在响应体里（{"detail": "..."}），别只报 "HTTP Error 500"
        detail = ""
        try:
            body = exc.read().decode("utf-8", "replace")
            try:
                obj = json.loads(body)
                detail = obj.get("detail") or obj.get("message") or body
            except Exception:
                detail = body
        except Exception:
            pass
        detail = str(detail or "").strip()
        raise RuntimeError("HTTP %s：%s" % (exc.code, detail or exc.reason))
    return json.loads(raw)


def port_from_url(url, default=6185):
    try:
        return int(str(url).rstrip("/").rsplit(":", 1)[-1])
    except Exception:
        return default


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f %s" % (n, unit) if unit != "B" else "%d B" % n
        n /= 1024.0


# ---------------------------------------------------------------- 网络下载

GITHUB_MIRRORS = [
    "https://gh-proxy.com/",             # 实测国内最快（同一文件比直连快 20 倍）
    "",                                  # 直连兜底
    "https://ghproxy.net/",
]


def _mirror_variants(url):
    out = []
    for m in GITHUB_MIRRORS:
        cand = m + url
        if cand not in out:
            out.append(cand)
    return out


def fetch_json_any(url, timeout=20):
    """依次尝试直连和镜像，返回 (数据, 实际url) 或抛异常。"""
    last = None
    for u in _mirror_variants(url):
        try:
            req = urlrequest.Request(u, headers={
                "User-Agent": "Bifrost",
                "Accept": "application/vnd.github+json",
            })
            with urlrequest.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8")), u
        except Exception as exc:
            last = exc
    raise last or RuntimeError("全部镜像失败")


def download_file(url, dst, progress=None, timeout=60,
                  slow_bps=25 * 1024, slow_secs=20, expect_size=0):
    """
    带镜像回退、断点续传与进度回调的下载。

    和旧版的区别（重要）：
      * 换源**不再删掉已下好的部分**，下一次尝试用 Range 续传；服务器不支持就从 0 重来
      * 只有"连续 slow_secs 秒平均速度都低于 slow_bps"才判定这个源不行——
        大文件起步慢是常态，前几秒就换源会让 280 MB 的包永远下不完
      * 镜像返回 HTML（错误页）会直接判失败，不会把网页存成 zip
    返回实际使用的 url。
    """
    last = None
    for u in _mirror_variants(url):
        src_name = "直连" if u == url else u.split("//", 1)[1].split("/", 1)[0]
        have = os.path.getsize(dst) if os.path.isfile(dst) else 0
        if expect_size and have >= expect_size:
            return u
        headers = {"User-Agent": "Bifrost"}
        if have:
            headers["Range"] = "bytes=%d-" % have
        try:
            req = urlrequest.Request(u, headers=headers)
            with urlrequest.urlopen(req, timeout=timeout) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "text/html" in ctype:
                    raise RuntimeError("%s 返回的是网页不是文件（镜像失效）" % src_name)
                total = int(resp.headers.get("Content-Length") or 0)
                if resp.status == 206 and have:
                    total = have + total
                else:
                    have = 0            # 服务器忽略 Range，从头写
                done = have
                t0 = time.time()
                base_done = have
                step = max(1, (expect_size or total) // 40) if (total or expect_size) else 512 * 1024
                next_report = done + step
                with open(dst, "ab" if have else "wb") as f:
                    while True:
                        chunk = resp.read(128 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        f.flush()
                        done += len(chunk)
                        elapsed = time.time() - t0
                        if elapsed > slow_secs and (done - base_done) / elapsed < slow_bps:
                            raise RuntimeError(
                                "%s 太慢（%.0f KB/s）" % (src_name, (done - base_done) / elapsed / 1024))
                        if progress and done >= next_report:
                            next_report = done + step
                            progress(done, total or expect_size or done)
            if progress:
                progress(done, total or expect_size or done)
            if expect_size and os.path.getsize(dst) < expect_size:
                raise RuntimeError("%s 只下到 %s / %s"
                                   % (src_name, human_size(os.path.getsize(dst)),
                                      human_size(expect_size)))
            return u
        except Exception as exc:
            last = exc
            # 只有文件明显不是 zip（比如被写进错误页）才删；其余保留，留给下一个源续传
            try:
                if os.path.isfile(dst) and os.path.getsize(dst) < 4096:
                    with open(dst, "rb") as f:
                        head = f.read(4)
                    if head[:2] != b"PK":
                        os.remove(dst)
            except Exception:
                pass
    raise last or RuntimeError("下载失败")


# ====================================================================== MAS 探测

def is_mas_dir(path):
    if not path or not os.path.isdir(path):
        return False
    if not os.path.isfile(os.path.join(path, "DDLC.exe")):
        return False
    game = os.path.join(path, "game")
    return (os.path.isdir(os.path.join(game, "mod_assets", "monika"))
            or os.path.isdir(os.path.join(game, "Submods")))


def mas_roots():
    roots = []
    home = os.path.expanduser("~")
    for sub in ("Desktop", "Documents", "Downloads"):
        p = os.path.join(home, sub)
        if os.path.isdir(p):
            roots.append(p)
    for drive in "CDEFGHIJ":
        if not os.path.isdir(drive + ":\\"):
            continue
        for name in ("Games", "Game", "DDLC", "SteamLibrary",
                     "Program Files (x86)\\Steam\\steamapps\\common",
                     "Program Files\\Steam\\steamapps\\common"):
            p = "%s:\\%s" % (drive, name)
            if os.path.isdir(p):
                roots.append(p)
    return roots


def find_mas(extra=None, max_dirs=6000):
    roots = [r for r in (extra or []) if r and os.path.isdir(r)]
    for r in mas_roots():
        if r not in roots:
            roots.append(r)
    found, scanned = [], 0
    for root in roots:
        base_depth = len([x for x in root.split(os.sep) if x])
        for cur, dirs, files in os.walk(root):
            scanned += 1
            if scanned > max_dirs:
                return found, scanned
            depth = len([x for x in cur.split(os.sep) if x]) - base_depth
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
            if depth >= 3:
                dirs[:] = []
            if any(f.lower() == "ddlc.exe" for f in files) and is_mas_dir(cur):
                if cur not in found:
                    found.append(cur)
    return found, scanned


def submod_state(mas_dir, name):
    base = os.path.join(mas_dir, "game", "Submods", name)
    rpy = os.path.join(base, name + ".rpy")
    rpyc = os.path.join(base, name + ".rpyc")
    if not os.path.isfile(rpy):
        return "未安装"
    if not os.path.isfile(rpyc):
        return "待编译"
    if os.path.getmtime(rpyc) < os.path.getmtime(rpy):
        return "待重新编译"
    return "已装好"


def submod_source(name):
    for c in (
        os.path.join(BASE, "submods", name),
        os.path.join(BASE, "..", "submods", name),
        os.path.join(BASE, "bridge", "submod", "game", "Submods", name),
        os.path.join(BASE, "..", "mas-llm-bridge", "submod", "game", "Submods", name),
    ):
        c = os.path.abspath(c)
        if os.path.isdir(c):
            return c
    return None


SUBMOD_NAMES = ("MonikaAstrBot", "MonikaSweetTalk")


def install_submods(mas, log=print):
    """
    把 submods/ 里的两个子模组装进 <MAS>\\game\\Submods\\。
    旧版本先整目录备份（不覆盖、不删存档），装完删掉 .rpyc 让游戏重新编译。
    返回 [(名字, 状态)]。
    """
    if not is_mas_dir(mas):
        raise RuntimeError("这个目录不像 MAS：%s（里面没有 game\\Submods）" % mas)
    sub = os.path.join(mas, "game", "Submods")
    os.makedirs(sub, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = []
    for name in SUBMOD_NAMES:
        src = submod_source(name)
        if not src:
            log("[!] 找不到子模组源：%s（包里应有 submods 目录下的同名文件夹）" % name)
            out.append((name, "找不到源"))
            continue
        dst = os.path.join(sub, name)
        if os.path.isdir(dst):
            bak = dst + "_bak_" + stamp
            try:
                shutil.move(dst, bak)
                log("旧版本已备份：%s" % os.path.basename(bak))
            except Exception as exc:
                raise RuntimeError("备份旧版本失败（游戏可能正开着）：%s" % exc)
        shutil.copytree(src, dst)
        removed = 0
        for fn in os.listdir(dst):
            if fn.endswith((".rpyc", ".rpymc")):
                try:
                    os.remove(os.path.join(dst, fn))
                    removed += 1
                except Exception:
                    pass
        log("已装入 %s%s" % (name, "（清掉 %d 个旧 .rpyc）" % removed if removed else ""))
        out.append((name, "已装入"))
    return out


def _submod_skip(name):
    """这些目录名不是子模组本身，扫的时候跳过。"""
    return (not name
            or name in (".", "..")
            or name.lower() in ("__macosx", "__pycache__", "game", "submods",
                                "lib", "renpy", "cache", "saves", "savedir"))


def submod_scan(path):
    """
    嗅探一个 zip 或文件夹，返回可安装的子模组清单：
      [{"name": 名字, "src": 源, "members": None 或 [(zip内路径, 相对路径)], "count": 文件数}]
    认三种结构：
      · 打包成 game/Submods/<名字>/...（或任意层 .../Submods/<名字>/...）
      · 根目录就是子模组本身：<名字>/...rpy，或整个目录就是 <名字>
      · 一层套一层的 releases 壳，靠递归找 .rpy 兜住
    """
    path = os.path.abspath(path)
    items = []

    if os.path.isdir(path):
        hits = []
        for cur, dirs, files in os.walk(path):
            depth = cur[len(path):].count(os.sep)
            if depth >= 4:
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if not _submod_skip(d)]
            if any(f.lower().endswith((".rpy", ".rpyc")) for f in files):
                name = os.path.basename(cur)
                if not _submod_skip(name):
                    hits.append((cur, name))
                    dirs[:] = []          # 找到了就不再往里钻
        for cur, name in hits:
            cnt = sum(len(fs) for _, _, fs in os.walk(cur))
            items.append({"name": name, "src": cur, "members": None, "count": cnt})
        return items

    if not zipfile.is_zipfile(path):
        raise RuntimeError("这不是一个 zip，也不是文件夹：%s" % os.path.basename(path))

    with zipfile.ZipFile(path) as zf:
        raw = [n.replace("\\", "/") for n in zf.namelist() if not n.endswith("/")]

    groups = {}
    for n in raw:
        parts = [p for p in n.split("/") if p]
        if len(parts) < 2:
            continue
        low = [p.lower() for p in parts]
        if "submods" in low[:-1]:
            i = low.index("submods")
            if i + 2 < len(parts):                 # Submods/<名字>/文件…
                name, rel = parts[i + 1], "/".join(parts[i + 2:])
            else:
                continue
        elif "game" in low[:-1]:                   # game/ 下但不是 Submods 的，不是子模组
            continue
        else:                                      # 根目录直接是 <名字>/文件…
            name, rel = parts[0], "/".join(parts[1:])
        if _submod_skip(name):
            continue
        groups.setdefault(name, []).append((n, rel))

    for name, members in groups.items():
        if not any(rel.lower().endswith(".rpy") for _, rel in members):
            continue                               # 没有 .rpy，装进去也没用
        items.append({"name": name, "src": path, "members": members, "count": len(members)})
    return items


def install_submod_items(mas, items, log=print):
    """按 submod_scan 的清单装子模组。备份旧版、清 .rpyc、不碰存档。"""
    if not is_mas_dir(mas):
        raise RuntimeError("这个目录不像 MAS：%s（里面没有 game\\Submods）" % mas)
    sub = os.path.join(mas, "game", "Submods")
    os.makedirs(sub, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = []
    for it in items:
        name = str(it.get("name") or "").strip()
        if not name or name != os.path.basename(name) or name in (".", ".."):
            out.append((name or "?", "名字不合法，跳过"))
            continue
        dst = os.path.join(sub, name)
        staged = None
        src = it["src"]
        if it.get("members") is None:
            # 源就在目标目录里（拿已装的那份重装）：先搬到临时区，否则会被自己挪走
            sp, dp = os.path.abspath(src), os.path.abspath(dst)
            if sp == dp or sp.startswith(dp + os.sep):
                tmp = tempfile.mkdtemp(prefix="bifrost_submod_")
                staged = os.path.join(tmp, name)
                shutil.copytree(sp, staged)
                src = staged
                log("源在目标目录里，先拷到临时区再装")
        if os.path.isdir(dst):
            bak = dst + "_bak_" + stamp
            try:
                shutil.move(dst, bak)
                log("旧版本已备份：%s" % os.path.basename(bak))
            except Exception as exc:
                raise RuntimeError("备份旧版本失败（游戏可能正开着）：%s" % exc)
        if it.get("members") is None:
            shutil.copytree(src, dst)
        else:
            root_abs = os.path.abspath(dst)
            with zipfile.ZipFile(it["src"]) as zf:
                for member, rel in it["members"]:
                    target = os.path.abspath(os.path.join(dst, *rel.split("/")))
                    if not target.startswith(root_abs + os.sep) and target != root_abs:
                        continue                   # 拦住 ../ 逃逸
                    parent = os.path.dirname(target)
                    if parent and not os.path.isdir(parent):
                        os.makedirs(parent)
                    with zf.open(member) as rf, open(target, "wb") as wf:
                        shutil.copyfileobj(rf, wf)
        removed = 0
        for cur, _dirs, files in os.walk(dst):
            for fn in files:
                if fn.endswith((".rpyc", ".rpymc")):
                    try:
                        os.remove(os.path.join(cur, fn))
                        removed += 1
                    except Exception:
                        pass
        log("已装入 %s%s" % (name, "（清掉 %d 个旧 .rpyc）" % removed if removed else ""))
        out.append((name, "已装入"))
        if staged:
            shutil.rmtree(os.path.dirname(staged), ignore_errors=True)
    return out


def ask_choice(parent, title, message, options):
    """模态选择框：options = [(按钮文字, 说明), ...]，返回下标，取消返回 None。"""
    res = {"i": None}
    win = tk.Toplevel(parent)
    win.title(title)
    win.resizable(False, False)
    win.transient(parent)
    win.configure(bg=DDLC["bg"])
    try:
        win.iconify()
        win.deiconify()
    except Exception:
        pass
    tk.Label(win, text=message, justify="left", anchor="w", bg=DDLC["bg"],
             fg=DDLC["ink"], font=ddlc_font(("Microsoft YaHei UI",), 9),
             wraplength=460).pack(padx=18, pady=(16, 10), anchor="w")
    for i, item in enumerate(options):
        label, hint = item[0], (item[1] if len(item) > 1 else "")
        tk.Button(win, text=label, width=54, anchor="w", bd=0, relief="flat",
                  bg=DDLC["pink_soft"], fg=DDLC["ink"],
                  activebackground=DDLC["pink"], activeforeground=DDLC["ink"],
                  cursor="hand2", font=ddlc_font(("Microsoft YaHei UI",), 9),
                  padx=10, pady=5,
                  command=lambda idx=i: (res.__setitem__("i", idx), win.destroy())
                  ).pack(padx=18, pady=(0, 4), anchor="w", fill="x")
        if hint:
            tk.Label(win, text=hint, fg=DDLC["muted"], bg=DDLC["bg"], justify="left",
                     anchor="w", wraplength=440,
                     font=ddlc_font(("Microsoft YaHei UI",), 8)
                     ).pack(padx=30, pady=(0, 8), anchor="w")
    tk.Button(win, text="取消", width=10, bd=0, relief="flat",
              bg=DDLC["panel"], fg=DDLC["muted"],
              activebackground=DDLC["pink_soft"], cursor="hand2",
              command=win.destroy).pack(padx=18, pady=(8, 16), anchor="e")
    win.grab_set()
    parent.wait_window(win)
    return res["i"]


# ---------------------------------------------------------------- 汉化状态

CN_PATCH_REPO = "Mon1-innovation/MAS-Simplified-Chinese-Patch"
CN_FORUM = "https://forum.monika.love/d/1878"
CN_NETDISK = "http://sp2.0721play.icu/MAS/MAS-PC/"


CN_PATCH_FILES = ("chs.rpa", "chs_gui.rpa")


def cn_state(mas):
    """返回 (是否汉化, 依据说明)。"""
    if not is_mas_dir(mas):
        return False, "未定位到 MAS"
    hints = []
    game = os.path.join(mas, "game")
    rpa = [n for n in CN_PATCH_FILES if os.path.isfile(os.path.join(game, n))]
    if len(rpa) == len(CN_PATCH_FILES):
        size = sum(os.path.getsize(os.path.join(game, n)) for n in rpa)
        hints.append("补丁 %s（%s）" % ("+".join(rpa), human_size(size)))
    tl = os.path.join(mas, "game", "tl", "chinese")
    if os.path.isdir(tl):
        try:
            n = len([x for x in os.listdir(tl)])
        except Exception:
            n = 0
        hints.append("game/tl/chinese（%d 项）" % n)
    for name in ("汉化说明.txt", "汉化补丁说明.txt"):
        p = os.path.join(mas, name)
        if os.path.isfile(p):
            hints.append(name)
    readme = os.path.join(mas, "README.html")
    if os.path.isfile(readme):
        try:
            with io.open(readme, encoding="utf-8", errors="ignore") as f:
                if "汉化" in f.read(4000):
                    hints.append("README.html 提及汉化")
        except Exception:
            pass
    if hints:
        return True, "、".join(hints)
    return False, "没发现 tl/chinese 或汉化说明.txt"


def mas_stats(mas):
    """收集一眼能看懂的状态数字。"""
    out = {}
    try:
        gifts = os.path.join(mas, "AvailableGift")
        if os.path.isdir(gifts):
            cats = [d for d in os.listdir(gifts)
                    if os.path.isdir(os.path.join(gifts, d))]
            files = 0
            for c in cats:
                try:
                    files += len([f for f in os.listdir(os.path.join(gifts, c))
                                  if f.lower().endswith(".gift")])
                except Exception:
                    pass
            out["gift_cats"] = len(cats)
            out["gifts"] = files
        sub = os.path.join(mas, "game", "Submods")
        if os.path.isdir(sub):
            out["submods"] = [d for d in os.listdir(sub)
                              if os.path.isdir(os.path.join(sub, d))]
        inst = os.path.join(mas, "MasInstaller.exe")
        out["installer"] = os.path.isfile(inst)
        out["exe"] = os.path.join(mas, "DDLC.exe")
    except Exception:
        pass
    return out


# ====================================================================== AstrBot 探测

def guess_astrbot_root():
    names = ("AstrBot", "astrbot", "Program Files\\AstrBot",
             "Program Files (x86)\\AstrBot", "Tools\\AstrBot")
    for drive in "CDEFGHIJ":
        if not os.path.isdir(drive + ":\\"):
            continue
        for name in names:
            p = "%s:\\%s" % (drive, name)
            if os.path.isdir(os.path.join(p, "instances")):
                return p
    return ""


def find_instances(root):
    found = []
    inst_root = os.path.join(root or "", "instances")
    if not os.path.isdir(inst_root):
        return found
    for name in sorted(os.listdir(inst_root)):
        inst = os.path.join(inst_root, name)
        if os.path.isfile(os.path.join(inst, "core", "main.py")):
            found.append(inst)
    return found


def read_dashboard_port(inst):
    for sub in ("core", ""):
        p = os.path.join(inst, sub, "data", "cmd_config.json")
        if os.path.isfile(p):
            try:
                with io.open(p, encoding="utf-8") as f:
                    data = json.load(f)
                port = (data.get("dashboard") or {}).get("port")
                if port:
                    return int(port)
            except Exception:
                pass
    return None


def read_key_hint(inst):
    """只读出 Key 名称和前缀（AstrBot 只存哈希）。"""
    db = None
    for sub in ("core", ""):
        d = os.path.join(inst, sub, "data")
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.endswith(".db") and "data" in name.lower():
                db = os.path.join(d, name)
                break
        if db:
            break
    if not db:
        return None, None
    tmp = None
    try:
        tmp = tempfile.mkdtemp(prefix="bifrost_")
        base = os.path.basename(db)
        for suffix in ("", "-wal", "-shm"):
            src = db + suffix
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(tmp, base + suffix))
        conn = sqlite3.connect(os.path.join(tmp, base))
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='api_keys'")
        if not cur.fetchone():
            conn.close()
            return None, None
        cols = [r[1] for r in cur.execute("PRAGMA table_info(api_keys)")]
        if "key_prefix" not in cols:
            conn.close()
            return None, None
        ncol = '"name"' if "name" in cols else "''"
        row = cur.execute('SELECT "key_prefix", %s FROM api_keys ORDER BY rowid DESC LIMIT 1'
                          % ncol).fetchone()
        conn.close()
        if row:
            return (row[0] or None), (row[1] if len(row) > 1 else None)
    except Exception:
        pass
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    return None, None


# ====================================================================== 桥接环境

PIP_MIRRORS = [
    ("https://pypi.tuna.tsinghua.edu.cn/simple", "清华镜像"),
    ("https://mirrors.aliyun.com/pypi/simple/", "阿里镜像"),
    ("", "PyPI 官方源"),
]


class Bridge(object):
    """桥接目录的运行时封装（venv、依赖、启动、配置）。"""

    def __init__(self, directory):
        self.dir = directory or find_bridge_dir()
        self.venv_py = os.path.join(self.dir, ".venv", "Scripts", "python.exe")
        self.req = os.path.join(self.dir, "requirements.txt")
        self.cfg = os.path.join(self.dir, "config.json")
        self.proc = None

    # ---- 状态
    def ready(self):
        return (os.path.isfile(self.venv_py)
                and os.path.isfile(os.path.join(self.dir, ".venv", "pyvenv.cfg")))

    def deps_ok(self):
        if not self.ready():
            return False
        try:
            r = subprocess.run([self.venv_py, "-c", "import fastapi, uvicorn, httpx"],
                               cwd=self.dir, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=60,
                               creationflags=NO_WINDOW)
            return r.returncode == 0
        except Exception:
            return False

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    # ---- 配置
    def read_cfg(self):
        cfg = {}
        if os.path.isfile(self.cfg):
            try:
                with io.open(self.cfg, encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                cfg = {}
        return cfg if isinstance(cfg, dict) else {}

    def write_cfg(self, patch):
        cfg = self.read_cfg()
        cfg.update(patch)
        with io.open(self.cfg, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return cfg

    # ---- 启动 / 停止
    def start(self, port, log):
        if self.running():
            return True, "已经在跑（PID %d）" % self.proc.pid
        if not os.path.isfile(self.venv_py):
            return False, "缺少 .venv\\Scripts\\python.exe，先点「一键安装依赖」"
        try:
            self.proc = subprocess.Popen(
                [self.venv_py, "-m", "uvicorn", "main:app",
                 "--host", "127.0.0.1", "--port", str(port)],
                cwd=self.dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                universal_newlines=True, bufsize=1, creationflags=NO_WINDOW)
        except Exception as exc:
            return False, str(exc)
        threading.Thread(target=self._pump, args=(self.proc, log), daemon=True).start()
        return True, "已启动，端口 %s" % port

    def _pump(self, proc, log):
        try:
            for line in iter(proc.stdout.readline, ""):
                line = (line or "").rstrip()
                if line:
                    log("[bridge] " + line)
        except Exception:
            pass
        try:
            proc.stdout.close()
        except Exception:
            pass
        log("[bridge] 进程退出，返回码 %s" % proc.poll())

    def stop(self):
        if not self.running():
            return False, "没在运行"
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                self.proc.terminate()
            return True, "已停止（PID %d）" % self.proc.pid
        except Exception as exc:
            return False, str(exc)


def host_python():
    cands = []
    exe = sys.executable or ""
    if exe.lower().endswith("pythonw.exe") and os.path.isfile(exe[:-1]):
        cands.append(exe[:-1])
    if exe:
        cands.append(exe)
    for name in ("python.exe", "python3.exe", "python"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    seen = set()
    for p in cands:
        if not p or p in seen:
            continue
        seen.add(p)
        try:
            r = subprocess.run([p, "-c", "import venv, ensurepip"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=30, creationflags=NO_WINDOW)
            if r.returncode == 0:
                return p
        except Exception:
            continue
    return None


def run_stream(cmd, cwd, log, timeout=None):
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, universal_newlines=True,
                                bufsize=1, creationflags=NO_WINDOW)
    except Exception as exc:
        log("启动命令失败：%s" % exc)
        return -1
    try:
        for line in iter(proc.stdout.readline, ""):
            line = (line or "").rstrip()
            if line:
                log("  " + line)
        proc.wait(timeout=timeout)
    except Exception as exc:
        log("命令执行异常：%s" % exc)
        try:
            proc.kill()
        except Exception:
            pass
        return -1
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
    return proc.returncode


# ====================================================================== 精灵包安装

def spritepack_scan(src):
    """扫描精灵包目录，返回 (资产根列表, gift 文件列表, json 表)。"""
    assets, gifts = [], []
    for cur, dirs, files in os.walk(src):
        if "mod_assets" in dirs:
            assets.append(os.path.join(cur, "mod_assets"))
        for name in files:
            if name.lower().endswith(".gift"):
                gifts.append(os.path.join(cur, name))
    jsons = {}
    for cur, _d, files in os.walk(src):
        for name in files:
            if not name.lower().endswith(".json"):
                continue
            p = os.path.join(cur, name)
            try:
                with io.open(p, encoding="utf-8") as f:
                    jsons[name.lower()] = json.load(f)
            except Exception:
                continue
    return assets, gifts, jsons


def spritepack_category(data, stem, jsons):
    for key in (stem + ".json", (data.get("giftname") or "") + ".json"):
        if key.lower() in jsons:
            d = jsons[key.lower()]
            if d.get("acs_type"):
                return d["acs_type"]
            if str(d.get("type")) == "2":
                return "clothes"
            if str(d.get("type")) == "1":
                return "hair"
    grp = (data.get("select_info") or {}).get("group")
    if grp:
        return grp
    return "misc"


def spritepack_install(src, mas, dry_run=False, log=print):
    """把 src 里的资产与 gift 装进 MAS，返回 (新增, 跳过, 失败) 清单。"""
    assets, gifts, jsons = spritepack_scan(src)
    if not assets and not gifts:
        raise RuntimeError("这个目录里没有 game/mod_assets 也没有 .gift")

    added, skipped, errors = [], [], []
    dst_base = os.path.join(mas, "game", "mod_assets")
    seen = set()
    for root in assets:
        for cur, _d, files in os.walk(root):
            rel = os.path.relpath(cur, root)
            for name in files:
                s = os.path.join(cur, name)
                d = os.path.join(dst_base, rel, name) if rel != "." else os.path.join(dst_base, name)
                if d in seen:
                    continue
                seen.add(d)
                if os.path.exists(d):
                    skipped.append(d)
                    continue
                added.append(d)
                if not dry_run:
                    try:
                        os.makedirs(os.path.dirname(d), exist_ok=True)
                        shutil.copy2(s, d)
                    except Exception as exc:
                        errors.append("%s：%s" % (d, exc))

    for g in gifts:
        stem = os.path.splitext(os.path.basename(g))[0]
        data = jsons.get((stem + ".json").lower())
        if data is None:
            for d in jsons.values():
                if (d.get("giftname") or "").lower() == stem.lower():
                    data = d
                    break
        cat = spritepack_category(data or {}, stem, jsons)
        dst_dir = os.path.join(mas, "AvailableGift", cat)
        d = os.path.join(dst_dir, os.path.basename(g))
        if os.path.exists(d):
            skipped.append(d)
            continue
        added.append(d + "   [%s]" % cat)
        if not dry_run:
            try:
                os.makedirs(dst_dir, exist_ok=True)
                shutil.copy2(g, d)
            except Exception as exc:
                errors.append("%s：%s" % (d, exc))

    if not dry_run and added:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        mf = os.path.join(BASE, "install_%s.log" % stamp)
        try:
            with io.open(mf, "w", encoding="utf-8") as f:
                f.write("# 安装记录 %s\n# 源：%s\n# MAS：%s\n\n" % (stamp, src, mas))
                for line in added:
                    f.write(line + "\n")
            log("安装清单：%s" % mf)
        except Exception:
            pass
    return added, skipped, errors


# ====================================================================== 备份

def backup_mas(mas, dst_zip, log=print):
    """备份存档 / 角色 / 礼物 / 子模组，写入 zip。"""
    items = [
        ("game/saves", os.path.join(mas, "game", "saves")),
        ("characters", os.path.join(mas, "characters")),
        ("AvailableGift", os.path.join(mas, "AvailableGift")),
        ("game/Submods", os.path.join(mas, "game", "Submods")),
    ]
    count = 0
    with zipfile.ZipFile(dst_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for arc_base, path in items:
            if not os.path.exists(path):
                continue
            if os.path.isfile(path):
                z.write(path, arc_base)
                count += 1
                continue
            for cur, _d, files in os.walk(path):
                for name in files:
                    full = os.path.join(cur, name)
                    rel = os.path.relpath(full, mas).replace(os.sep, "/")
                    try:
                        z.write(full, rel)
                        count += 1
                    except Exception as exc:
                        log("跳过 %s：%s" % (rel, exc))
    log("已备份 %d 个文件 → %s（%s）" % (count, dst_zip, human_size(os.path.getsize(dst_zip))))
    return count


BACKUP_SKIP_PREFIX = ("_submods_removed", "_cn_backup", "_game_backup", "_bak_")


def backup_game_full(mas, dst_zip, log=print):
    """整包备份：整个游戏目录（含存档、子模组、汉化），跳过历次备份目录避免自我膨胀。"""
    count = 0
    skipped = 0
    with zipfile.ZipFile(dst_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for cur, dirs, files in os.walk(mas):
            dirs[:] = [d for d in dirs
                       if not any(d.startswith(p) for p in BACKUP_SKIP_PREFIX)]
            for name in files:
                full = os.path.join(cur, name)
                rel = os.path.relpath(full, mas).replace(os.sep, "/")
                try:
                    z.write(full, rel)
                    count += 1
                except Exception as exc:
                    skipped += 1
                    if skipped <= 5:
                        log("跳过 %s：%s" % (rel, exc))
                if count and count % 500 == 0:
                    log("已打包 %d 个文件……" % count)
    log("整包备份完成：%d 个文件（跳过 %d 个）→ %s（%s）"
        % (count, skipped, dst_zip, human_size(os.path.getsize(dst_zip))))
    return count


def mas_saves_dirs(mas):
    """返回这个游戏里真实存在的存档目录（MAS 在 game/saves，原版在 saves）。"""
    out = []
    for rel in ("game/saves", "saves"):
        p = os.path.join(mas, *rel.split("/"))
        if os.path.isdir(p):
            out.append(p)
    return out


def installed_submods(mas):
    """列出 game/Submods 下真的是子模组的目录（有 .rpy，且不是备份）。"""
    sub = os.path.join(mas, "game", "Submods")
    out = []
    if not os.path.isdir(sub):
        return out
    for name in sorted(os.listdir(sub)):
        p = os.path.join(sub, name)
        if not os.path.isdir(p) or "_bak_" in name:
            continue
        has_rpy = any(f.lower().endswith((".rpy", ".rpym"))
                      for _, _, fs in os.walk(p) for f in fs)
        if has_rpy:
            out.append(name)
    return out


def uninstall_submods(mas, names, log=print):
    """
    卸载 = 把子模组目录整体挪到 <MAS>\\_submods_removed\\名字_时间戳。
    不删任何文件，随时可以挪回来；挪出 game 目录后 Ren'Py 就不会再加载它。
    """
    sub = os.path.join(mas, "game", "Submods")
    if not os.path.isdir(sub):
        raise RuntimeError("这个目录里没有 game\\Submods：%s" % mas)
    bin_dir = os.path.join(mas, "_submods_removed")
    os.makedirs(bin_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = []
    for name in names:
        name = str(name or "").strip()
        if not name or name != os.path.basename(name):
            out.append((name or "?", "名字不合法，跳过"))
            continue
        src = os.path.join(sub, name)
        if not os.path.isdir(src):
            out.append((name, "没装"))
            continue
        dst = os.path.join(bin_dir, "%s_%s" % (name, stamp))
        try:
            shutil.move(src, dst)
            log("已卸下 %s → %s" % (name, os.path.relpath(dst, mas)))
            out.append((name, "已卸下（可还原）"))
        except Exception as exc:
            raise RuntimeError("卸载 %s 失败（游戏可能正开着）：%s" % (name, exc))
    return out


# ====================================================================== 汉化补丁

def latest_cn_patch(log=print):
    """取汉化补丁最新 release 信息。"""
    url = "https://api.github.com/repos/%s/releases/latest" % CN_PATCH_REPO
    data, used = fetch_json_any(url, timeout=25)
    log("补丁发布信息来自：%s" % used)
    return data


def install_cn_patch(mas, progress_log, log=print):
    """
    下载最新汉化补丁并安装。
    补丁是 .rpa 归档（chs.rpa / chs_gui.rpa），直接替换 game/ 下的同名文件；
    也兼容 zip 形式的补丁包。被覆盖的文件先备份到 _cn_backup_时间戳/。
    返回 (tag, 写入文件数, 备份目录)
    """
    info = latest_cn_patch(log=log)
    tag = info.get("tag_name") or "unknown"
    assets = info.get("assets") or []
    payload_assets = [a for a in assets
                      if a.get("name", "").lower().endswith((".rpa", ".zip"))]
    if not payload_assets:
        raise RuntimeError("这个 release 没有 rpa/zip 补丁文件，请手动到发布页下载")

    game = os.path.join(mas, "game")
    stamp = time.strftime("%Y%m%d_%H%M%S")
    bdir = os.path.join(mas, "_cn_backup_%s" % stamp)
    written, replaced = [], []

    tmpdir = tempfile.mkdtemp(prefix="mas_cn_")
    try:
        for asset in payload_assets:
            name = asset["name"]
            size = asset.get("size") or 0
            log("补丁版本 %s　文件 %s（%s）" % (tag, name, human_size(size)))

            # 已经在用同版本（大小一致）就跳过
            dst_direct = os.path.join(game, name)
            if name.lower().endswith(".rpa") and os.path.isfile(dst_direct) \
                    and size and os.path.getsize(dst_direct) == size:
                log("  %s 已经是这个版本，跳过" % name)
                continue

            fpath = os.path.join(tmpdir, name)

            def prog(done, total, _n=name):
                if total:
                    progress_log("下载 %s %d%%（%s / %s）"
                                 % (_n, int(done * 100 / total),
                                    human_size(done), human_size(total)))
                else:
                    progress_log("下载 %s %s" % (_n, human_size(done)))

            try:
                download_file(asset["browser_download_url"], fpath, prog, timeout=120)
            except Exception as exc:
                log("  下载 %s 失败：%s" % (name, exc))
                raise
            log("  %s 下载完成（%s）" % (name, human_size(os.path.getsize(fpath))))

            if name.lower().endswith(".rpa"):
                if os.path.exists(dst_direct):
                    b = os.path.join(bdir, name)
                    os.makedirs(bdir, exist_ok=True)
                    shutil.copy2(dst_direct, b)
                    replaced.append("game/" + name)
                shutil.copy2(fpath, dst_direct)
                written.append("game/" + name)
            else:
                # zip 形式：解出 game/ 下文件
                outdir = os.path.join(tmpdir, "x_" + name)
                os.makedirs(outdir, exist_ok=True)
                with zipfile.ZipFile(fpath) as z:
                    z.extractall(outdir)
                for cur, _d, files in os.walk(outdir):
                    for f in files:
                        full = os.path.join(cur, f)
                        rel = os.path.relpath(full, outdir).replace(os.sep, "/")
                        low = rel.lower()
                        idx = low.find("game/")
                        if idx < 0:
                            continue
                        rel = rel[idx:]
                        dst = os.path.join(mas, *rel.split("/"))
                        if os.path.exists(dst):
                            b = os.path.join(bdir, *rel.split("/"))
                            os.makedirs(os.path.dirname(b), exist_ok=True)
                            shutil.copy2(dst, b)
                            replaced.append(rel)
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copy2(full, dst)
                        written.append(rel)

        if not written:
            log("没有需要写入的文件（都已是最新）")
        else:
            log("写入 %d 个文件，覆盖备份 %d 个 → %s"
                % (len(written), len(replaced), bdir if replaced else "（无覆盖）"))
        return tag, len(written), (bdir if replaced else "")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ====================================================================== MAS 本体下载

MAS_REPO = "Monika-After-Story/MonikaModDev"


def mas_release(log=print):
    url = "https://api.github.com/repos/%s/releases/latest" % MAS_REPO
    data, used = fetch_json_any(url, timeout=25)
    log("MAS 发布信息来自：%s" % used)
    return data


def mas_bundle_assets(info):
    """列出 release 里所有可用的 MAS 安装 zip：[(asset, 是否自带 DDLC 本体)]"""
    out = []
    for a in (info.get("assets") or []):
        n = (a.get("name") or "").lower()
        if not n.endswith(".zip") or "spritepack" in n:
            continue
        if "dlx" in n:
            out.append((a, True))
        elif "mod" in n:
            out.append((a, False))
    out.sort(key=lambda x: not x[1])          # 自带本体的排前面
    return out


def mas_bundle_asset(info):
    """兼容旧调用：优先返回自带 DDLC 本体的整包"""
    lst = mas_bundle_assets(info)
    return lst[0] if lst else (None, False)


def _mod_root_of(tmpdir):
    """在解压出的临时目录里找 MAS 的根：含 game 子目录、层级最浅的那层"""
    best = ""
    for cur, dirs, files in os.walk(tmpdir):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
        if any(d.lower() == "game" for d in dirs):
            if not best or cur.count(os.sep) < best.count(os.sep):
                best = cur
    return best


def _plan_copy(src, dst):
    """列出 (源文件, 目标文件) 对应关系，不碰目标端已有文件"""
    plan = []
    for cur, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
        rel = os.path.relpath(cur, src)
        base = dst if rel == "." else os.path.join(dst, rel)
        for f in files:
            plan.append((os.path.join(cur, f), os.path.join(base, f)))
    return plan


def merge_into_game(mod_root, game_dir, log=print):
    """
    把纯 Mod 包解出来的文件合并进已有的 DDLC 游戏根目录。
    只备份「确实会被覆盖」的原有文件，不整包复制几百 MB。
    返回 (写入数, 备份数, 备份目录)
    """
    pairs = []
    game_sub = os.path.join(mod_root, "game")
    if os.path.isdir(game_sub):                      # 标准结构：mod 根下就是 game/
        for name in os.listdir(mod_root):
            p = os.path.join(mod_root, name)
            if name.lower() == "game":
                pairs.extend(_plan_copy(game_sub, os.path.join(game_dir, "game")))
            elif os.path.isfile(p):
                pairs.append((p, os.path.join(game_dir, name)))
    else:                                            # 兜底：整个解压结果当 game 用
        pairs.extend(_plan_copy(mod_root, game_dir))

    backup = os.path.join(game_dir, "_game_backup_%s" % time.strftime("%Y%m%d_%H%M%S"))
    hit = [d for s, d in pairs if os.path.exists(d)]
    for d in hit:
        b = os.path.join(backup, os.path.relpath(d, game_dir))
        os.makedirs(os.path.dirname(b), exist_ok=True)
        shutil.copy2(d, b)
    for s, d in pairs:
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copy2(s, d)
    rels = [os.path.relpath(d, game_dir).replace("\\", "/") for d in hit]
    return len(pairs), len(hit), (backup if hit else ""), rels


def cn_snapshot(game_dir):
    """记录汉化现状：tl/chinese 条目数 + 两个汉化包的大小"""
    snap = {"tl": 0, "files": {}}
    tl = os.path.join(game_dir, "game", "tl", "chinese")
    if os.path.isdir(tl):
        snap["tl"] = sum(len(fs) for _, _, fs in os.walk(tl))
    for name in CN_PATCH_FILES:
        p = os.path.join(game_dir, "game", name)
        if os.path.isfile(p):
            snap["files"][name] = os.path.getsize(p)
    return snap


def cn_diff(before, after):
    """对比合并前后的汉化状态，返回要说给用户听的问题列表"""
    notes = []
    if before["tl"] and after["tl"] < before["tl"]:
        notes.append("中文文本条目从 %d 掉到 %d" % (before["tl"], after["tl"]))
    for name, size in before["files"].items():
        now = after["files"].get(name)
        if now is None:
            notes.append("汉化包 %s 不见了" % name)
        elif now != size:
            notes.append("汉化包 %s 被改动了（%s → %s）"
                         % (name, human_size(size), human_size(now)))
    return notes


def install_mas_bundle(dest_dir, progress_log, log=print, mode="auto"):
    """
    下载并安装 MAS。
      mode="base" 只装自带 DDLC 本体的整包，解到 dest_dir（新建一套游戏）
      mode="mod"  只装纯 Mod 包，合并进 dest_dir（已有的 DDLC 游戏根，不新建文件夹）
      mode="auto" 按包里有没有本体自动判断
    返回 (tag, 实际游戏根目录)
    """
    info = mas_release(log=log)
    tag = info.get("tag_name") or "unknown"
    lst = mas_bundle_assets(info)
    if not lst:
        raise RuntimeError("这个 release 里没有可用的 zip 包")

    asset, has_base = None, False
    if mode == "base":
        for a, hb in lst:
            if hb:
                asset, has_base = a, True
                break
    elif mode == "mod":
        for a, hb in lst:
            if not hb:
                asset, has_base = a, False
                break

    if asset is None:
        if mode == "base":
            raise RuntimeError("这个版本没有自带 DDLC 本体的整包，只能用「仅 Mod」方式装进已有游戏")
        if mode == "mod":
            raise RuntimeError("这个版本没找到纯 Mod 包")
        asset, has_base = lst[0]

    log("版本 %s　包 %s（%s）　%s"
        % (tag, asset["name"], human_size(asset.get("size") or 0),
           "含 DDLC 本体" if has_base else "纯 Mod，需装到已有游戏目录"))

    if not has_base:
        if not os.path.isdir(dest_dir):
            raise RuntimeError("纯 Mod 包必须装进一个已存在的游戏目录：%s" % dest_dir)
        if not (os.path.isfile(os.path.join(dest_dir, "DDLC.exe"))
                or os.path.isdir(os.path.join(dest_dir, "game"))):
            raise RuntimeError("%s 不像 DDLC 游戏目录（里面没有 DDLC.exe，也没有 game 文件夹）"
                               % dest_dir)

    tmpdir = tempfile.mkdtemp(prefix="mas_dl_")
    zpath = os.path.join(tmpdir, asset["name"])
    try:
        def prog(done, total):
            if total:
                progress_log("下载 %d%%（%s / %s）"
                             % (int(done * 100 / total), human_size(done), human_size(total)))
            else:
                progress_log("已下载 %s" % human_size(done))

        download_file(asset["browser_download_url"], zpath, prog, timeout=120,
                      expect_size=asset.get("size") or 0)
        log("下载完成（%s），开始解压……" % human_size(os.path.getsize(zpath)))
        root, notes = unpack_bundle(zpath, dest_dir, has_base=has_base, log=log)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    return tag, root, (notes if not has_base else [])


def unpack_bundle(zpath, dest_dir, has_base=True, log=print):
    """
    把一个已下载好的 MAS zip 装到 dest_dir。
      has_base=True  整包：解压即得到一套完整游戏，返回真正含 DDLC.exe 的那层
      has_base=False 纯 Mod：解压后合并进已有游戏根（覆盖前备份，合并后校验汉化）
    返回 (游戏根, 汉化问题列表)。下载失败时也可以让用户手动下好 zip 走这条路。
    """
    notes = []
    if not os.path.isfile(zpath):
        raise RuntimeError("找不到 zip：%s" % zpath)
    if not has_base:
        if not os.path.isdir(dest_dir):
            raise RuntimeError("纯 Mod 包必须装进一个已存在的游戏目录：%s" % dest_dir)
        if not (os.path.isfile(os.path.join(dest_dir, "DDLC.exe"))
                or os.path.isdir(os.path.join(dest_dir, "game"))):
            raise RuntimeError("%s 不像 DDLC 游戏目录（里面没有 DDLC.exe，也没有 game 文件夹）"
                               % dest_dir)
    try:
        with zipfile.ZipFile(zpath) as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError("zip 是坏的，损坏条目：%s（重新下载一次）" % bad)
            names = z.namelist()
    except zipfile.BadZipFile:
        raise RuntimeError("这不是一个完整的 zip（可能下了一半）。删掉重下，"
                           "或用浏览器把 release 里的 zip 下好，再用「从本地 zip 安装」。")

    if has_base:
        os.makedirs(dest_dir, exist_ok=True)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(dest_dir)
        log("解压 %d 个条目到 %s" % (len(names), dest_dir))
        root = ""
        for cur, dirs, files in os.walk(dest_dir):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
            if any(f.lower() == "ddlc.exe" for f in files):
                root = cur
                break
        if not root:
            raise RuntimeError("解压完了但没找到 DDLC.exe，可能包结构变了，手动看下 %s"
                               % dest_dir)
        return root, notes

    exdir = tempfile.mkdtemp(prefix="mas_mod_")
    try:
        with zipfile.ZipFile(zpath) as z:
            z.extractall(exdir)
        log("解压 %d 个条目完成，准备合并进 %s" % (len(names), dest_dir))
        mod_root = _mod_root_of(exdir) or exdir
        log("识别到 Mod 根：%s" % os.path.basename(mod_root))
        snap_before = cn_snapshot(dest_dir)
        total, nbak, bak, rels = merge_into_game(mod_root, dest_dir, log=log)
        log("合并 %d 个文件；覆盖前已备份 %d 个原文件%s"
            % (total, nbak, ("到 " + bak) if bak else ""))
        snap_after = cn_snapshot(dest_dir)
        notes = cn_diff(snap_before, snap_after)
        cn_hit = [r for r in rels if r.startswith("game/tl/chinese/")]
        if cn_hit:
            notes.append("有 %d 个中文文本文件被新版覆盖（例：%s）"
                         % (len(cn_hit), cn_hit[0]))
        for note in notes:
            log("[!] 汉化校验：%s" % note)
        if snap_before["tl"] or snap_before["files"]:
            if notes:
                log("[!] 合并动到了汉化资源，建议合并完点一次「下载并安装汉化补丁」以恢复中文")
            else:
                log("汉化校验通过：中文条目 %d 个、汉化包 %d 个均未受影响"
                    % (snap_after["tl"], len(snap_after["files"])))
    finally:
        shutil.rmtree(exdir, ignore_errors=True)
    return dest_dir, notes


# ====================================================================== 主界面

# ---------------------------------------------------------------- 外观（DDLC 风格）

DDLC = {
    "bg": "#FFF6F9",          # 背景：很淡的粉白
    "panel": "#FFFFFF",
    "pink": "#FF9EC4",
    "pink_dark": "#E8608F",
    "pink_soft": "#FFE4EF",
    "line": "#F6C7D9",
    "ink": "#4B3A45",
    "muted": "#9A8792",
    "ok": "#3FA36B",
    "bad": "#C9607F",
    "log_bg": "#FFFFFF",
}


def ddlc_font(candidates, size, weight="normal", slant="roman"):
    """挑一个本机有的字体，挑不到就用 Segoe UI。"""
    try:
        import tkinter.font as tkfont
        fams = set(tkfont.families())
    except Exception:
        fams = set()
    for fam in candidates:
        if fam in fams:
            return (fam, size, weight, slant) if slant != "roman" else (fam, size, weight)
    return ("Segoe UI", size, weight)


def apply_ddlc_theme(root):
    """把整套 ttk 控件刷成 DDLC 的粉白配色。"""
    root.configure(bg=DDLC["bg"])
    st = ttk.Style(root)
    try:
        st.theme_use("clam")          # clam 才肯听话改颜色
    except Exception:
        pass
    base = ddlc_font(("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"), 9)

    st.configure(".", background=DDLC["bg"], foreground=DDLC["ink"], font=base)
    st.configure("TFrame", background=DDLC["bg"])
    st.configure("TLabel", background=DDLC["bg"], foreground=DDLC["ink"])
    st.configure("Muted.TLabel", foreground=DDLC["muted"])
    st.configure("Good.TLabel", foreground=DDLC["ok"])
    st.configure("Bad.TLabel", foreground=DDLC["bad"])

    st.configure("TLabelframe", background=DDLC["bg"], bordercolor=DDLC["line"],
                 relief="solid", borderwidth=1)
    st.configure("TLabelframe.Label", background=DDLC["bg"],
                 foreground=DDLC["pink_dark"], font=base)

    st.configure("TButton", background=DDLC["pink_soft"], foreground=DDLC["ink"],
                 bordercolor=DDLC["line"], borderwidth=1, focusthickness=0,
                 padding=(10, 5), relief="flat")
    st.map("TButton",
           background=[("pressed", DDLC["pink_dark"]), ("active", DDLC["pink"])],
           foreground=[("pressed", "#FFFFFF"), ("active", DDLC["ink"])],
           bordercolor=[("active", DDLC["pink_dark"])])

    st.configure("TNotebook", background=DDLC["bg"], borderwidth=0, tabmargins=(0, 4, 0, 0))
    st.configure("TNotebook.Tab", background=DDLC["panel"], foreground=DDLC["muted"],
                 padding=(18, 7), bordercolor=DDLC["line"], borderwidth=1)
    st.map("TNotebook.Tab",
           background=[("selected", DDLC["pink_soft"]), ("active", DDLC["pink_soft"])],
           foreground=[("selected", DDLC["pink_dark"]), ("active", DDLC["pink_dark"])])

    st.configure("TEntry", fieldbackground="#FFFFFF", foreground=DDLC["ink"],
                 bordercolor=DDLC["line"], lightcolor=DDLC["line"],
                 darkcolor=DDLC["line"], padding=4)
    st.map("TEntry", bordercolor=[("focus", DDLC["pink"])])
    st.configure("TCombobox", fieldbackground="#FFFFFF", background=DDLC["pink_soft"],
                 bordercolor=DDLC["line"], arrowcolor=DDLC["pink_dark"], padding=4)
    st.configure("TCheckbutton", background=DDLC["bg"], foreground=DDLC["ink"])
    st.map("TCheckbutton", background=[("active", DDLC["bg"])])
    st.configure("Vertical.TScrollbar", background=DDLC["pink_soft"],
                 troughcolor=DDLC["bg"], bordercolor=DDLC["bg"],
                 arrowcolor=DDLC["pink_dark"], relief="flat")
    st.configure("TSeparator", background=DDLC["line"])


def style_text(widget, height=None, size=9):
    """给 ScrolledText 这类 tk 原生控件上色。"""
    widget.configure(bg=DDLC["log_bg"], fg=DDLC["ink"], insertbackground=DDLC["pink_dark"],
                     relief="flat", highlightthickness=1,
                     highlightbackground=DDLC["line"], highlightcolor=DDLC["pink"],
                     font=ddlc_font(("Cascadia Mono", "Consolas", "Microsoft YaHei UI"), size),
                     selectbackground=DDLC["pink_soft"], selectforeground=DDLC["ink"])


class BifrostApp(object):
    def __init__(self, root):
        self.root = root
        self.cfg = load_cfg()
        self.bridge = Bridge(self.cfg.get("bridge_dir") or find_bridge_dir())
        self.log_queue = []
        self.astr_proc = None
        self.astr_instance = ""
        self.busy = False

        root.title("BIFROST ♡ MAS × AstrBot  v%s" % APP_VER)
        root.geometry("1060x850")
        root.minsize(980, 720)

        self._build_header()
        self._build_tabs()
        self._build_log()
        self._polish_widgets()
        self.nb.select(0)
        self._poll_status()
        self._drain_log()

        self.log("%s v%s 已启动" % (APP_NAME, APP_VER))
        self.log("程序目录：%s" % BASE)
        self.log("桥接目录：%s" % self.bridge.dir)
        self.log("先看「首页」的体检结果，缺什么补什么。")
        if not os.path.isdir(self.bridge.dir):
            self.log("[!] 没找到桥接目录（%s）。把 exe 放到项目根目录，"
                     "或在「桥接器 → 切换桥接目录」里指定。" % self.bridge.dir)
        self.root.after(600, self._first_run_scan)

    def _first_run_scan(self):
        """首次启动没配 MAS 的话，后台扫一遍，找到就自己填上。"""
        if is_mas_dir(self.v_mas.get().strip()):
            self.on_refresh_game()
            return

        def work():
            found, scanned = find_mas([], max_dirs=3000)
            if found:
                self.log("自动找到 %d 个 MAS（扫了 %d 个目录）" % (len(found), scanned))
                self.root.after(0, lambda: self._apply_mas(found, scanned, ""))
            else:
                self.log("没自动找到 MAS（扫了 %d 个目录），用「浏览」手动选。" % scanned)

        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------- 顶部

    def _build_header(self):
        bar = tk.Frame(self.root, bg=DDLC["pink_soft"])
        bar.pack(fill="x")
        tk.Frame(bar, bg=DDLC["pink"], height=2).pack(fill="x", side="bottom")

        inner = tk.Frame(bar, bg=DDLC["pink_soft"])
        inner.pack(fill="x", padx=14, pady=(8, 7))
        logo = ddlc_font(("Segoe Print", "Segoe Script", "Ink Free", "Georgia"), 18, "bold")
        tk.Label(inner, text="BIFROST", font=logo, bg=DDLC["pink_soft"],
                 fg=DDLC["pink_dark"]).pack(side="left")
        tk.Label(inner, text="♡", font=logo, bg=DDLC["pink_soft"],
                 fg=DDLC["pink"]).pack(side="left", padx=(4, 10))
        tk.Label(inner, text="MAS × AstrBot 部署器   v" + APP_VER,
                 font=ddlc_font(("Microsoft YaHei UI",), 9),
                 bg=DDLC["pink_soft"], fg=DDLC["muted"]).pack(side="left", pady=(7, 0))
        tk.Label(inner, text="JUST BIFROST", font=ddlc_font(("Segoe Print", "Georgia"), 9, "bold"),
                 bg=DDLC["pink_soft"], fg=DDLC["pink"]).pack(side="right", pady=(6, 0))

        self.lbls = {}
        status = tk.Frame(self.root, bg=DDLC["bg"])
        status.pack(fill="x", padx=14, pady=(8, 0))
        for i, (key, text) in enumerate((("mas", "游戏"), ("cn", "汉化"),
                                         ("bridge", "桥接"), ("astr", "AstrBot"))):
            lab = tk.Label(status, text="● %s  未知" % text, bg=DDLC["bg"],
                           fg=DDLC["muted"], font=ddlc_font(("Microsoft YaHei UI",), 9))
            lab.grid(row=0, column=i, padx=(0, 18), pady=2, sticky="w")
            self.lbls[key] = lab

    def _polish_widgets(self):
        """把散在各页签里的 tk 原生 Text 也刷成同一套配色。"""
        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Text):
                    style_text(c)
                walk(c)
        walk(self.root)

    def _set_state(self, key, ok, text):
        lab = self.lbls.get(key)
        if lab:
            lab.configure(text="● " + text,
                          fg=DDLC["ok"] if ok else DDLC["bad"])

    # ---------------------------------------------------------- 页签

    def _build_tabs(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=12, pady=6)
        self._tab_home()
        self._tab_game()
        self._tab_bridge()
        self._tab_astrbot()
        self._tab_sprite()
        self._tab_diag()

    # ---- 首页
    def _tab_home(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text=" 首页 ")

        box = ttk.LabelFrame(f, text=" 一键体检 ")
        box.pack(fill="x", padx=10, pady=10)
        ttk.Label(box, text="扫描 MAS、汉化、桥接依赖、AstrBot，告诉你还差什么。",
                  foreground="#555").pack(anchor="w", padx=10, pady=(8, 4))
        btns = ttk.Frame(box)
        btns.pack(anchor="w", padx=10, pady=(0, 10))
        ttk.Button(btns, text="开始体检", command=self.on_doctor).pack(side="left")
        ttk.Button(btns, text="启动游戏", command=self.on_launch_game).pack(side="left", padx=6)
        ttk.Button(btns, text="启动桥接", command=self.on_start_bridge).pack(side="left")
        ttk.Button(btns, text="打开桥接面板",
                   command=lambda: webbrowser.open(self.v_url.get().strip()
                                                   or "http://127.0.0.1:6185")).pack(side="left", padx=6)

        info = ttk.LabelFrame(f, text=" 当前环境 ")
        info.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.txt_home = ScrolledText(info, height=16, wrap="word")
        self.txt_home.pack(fill="both", expand=True, padx=8, pady=8)
        self.txt_home.configure(state="disabled")
        self._home_write("点「开始体检」看结果。")

    def _home_write(self, text):
        self.txt_home.configure(state="normal")
        self.txt_home.insert("end", text + "\n")
        self.txt_home.see("end")
        self.txt_home.configure(state="disabled")

    # ---- 游戏与汉化
    def _tab_game(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text=" 游戏与汉化 ")

        dirbox = ttk.LabelFrame(f, text=" MAS 目录 ")
        dirbox.pack(fill="x", padx=10, pady=(10, 6))
        self.v_mas = tk.StringVar(value=self.cfg.get("mas_root", ""))
        row = ttk.Frame(dirbox)
        row.pack(fill="x", padx=10, pady=8)
        ttk.Entry(row, textvariable=self.v_mas).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="浏览", width=6, command=self._pick_mas).pack(side="left", padx=4)
        ttk.Button(row, text="自动检测", width=9, command=self.on_detect_mas).pack(side="left")

        self.txt_game = ScrolledText(f, height=9, wrap="word")
        self.txt_game.pack(fill="x", padx=10, pady=6)
        self.txt_game.configure(state="disabled")

        act = ttk.LabelFrame(f, text=" 操作 ")
        act.pack(fill="x", padx=10, pady=6)
        grid = ttk.Frame(act)
        grid.pack(fill="x", padx=10, pady=8)
        buttons = [
            ("启动游戏", self.on_launch_game),
            ("打开游戏目录", lambda: self._open_dir(self.v_mas.get().strip())),
            ("下载安装 MAS 本体", self.on_download_mas),
            ("从本地 zip 安装", self.on_install_zip),
            ("安装子模组", self.on_install_submods),
            ("卸载子模组", self.on_uninstall_submods),
            ("备份存档", self.on_backup),
            ("备份整个游戏", self.on_backup_full),
            ("打开存档文件夹", self.on_open_saves),
            ("打开联机汉化帖", lambda: webbrowser.open(CN_FORUM)),
            ("打开汉化网盘", lambda: webbrowser.open(CN_NETDISK)),
            ("下载并安装汉化补丁", self.on_install_cn),
            ("运行 MasInstaller", self.on_run_installer),
            ("刷新状态", self.on_refresh_game),
        ]
        for i, (t, cb) in enumerate(buttons):
            r, c = divmod(i, 4)
            ttk.Button(grid, text=t, command=cb).grid(row=r, column=c, padx=4, pady=4, sticky="ew")
        for i in range(4):
            grid.columnconfigure(i, weight=1)

        note = ttk.LabelFrame(f, text=" 说明 ")
        note.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        tip = (
            "① 没装过游戏 → 「下载安装 MAS 本体」：走镜像下官方最新版（含 DDLC 本体，约 280 MB），解压后自动定位。\n"
            "② 要中文 → 「下载并安装汉化补丁」：换 game 里的 chs.rpa + chs_gui.rpa，旧文件自动备份到 _cn_backup_时间戳。\n"
            "③ 想整包重装 → 「打开汉化网盘」拿整合包，解压即用；覆盖前先点「备份存档」。\n"
            "补丁版本要和本体对上（0.12.20.x 配 MAS 0.12.20）。装完打不开就把备份的 rpa 拷回 game 还原。"
        )
        ttk.Label(note, text=tip, justify="left", wraplength=940,
                  foreground="#444").pack(anchor="w", padx=12, pady=10)

    # ---- 桥接
    def _tab_bridge(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text=" 桥接器 ")

        cf = ttk.LabelFrame(f, text=" 配置（保存后写入 config.json） ")
        cf.pack(fill="x", padx=10, pady=(10, 6))

        self.v_url = tk.StringVar(value=self.cfg.get("astrbot_base_url", ""))
        self.v_key = tk.StringVar(value=self.cfg.get("astrbot_api_key", ""))
        self.v_user = tk.StringVar(value=self.cfg.get("astrbot_username", "monika_player"))
        self.v_port = tk.StringVar(value=str(self.cfg.get("port", 8765)))
        self.v_chars = tk.StringVar(value=str(self.cfg.get("max_reply_chars", 260)))
        self.v_turns = tk.StringVar(value=str(self.cfg.get("history_limit", 8)))

        rows = [("AstrBot 地址", self.v_url, False), ("API Key", self.v_key, True),
                ("玩家名", self.v_user, False), ("桥接端口", self.v_port, False),
                ("回复字数上限", self.v_chars, False), ("记忆轮数", self.v_turns, False)]
        for i, (label, var, secret) in enumerate(rows):
            r, c = divmod(i, 2)
            cell = ttk.Frame(cf)
            cell.grid(row=r, column=c, sticky="ew", padx=8, pady=4)
            ttk.Label(cell, text=label, width=12).pack(side="left")
            ttk.Entry(cell, textvariable=var, show="*" if secret else "").pack(
                side="left", fill="x", expand=True)
        cf.columnconfigure(0, weight=1)
        cf.columnconfigure(1, weight=1)

        grid = ttk.Frame(f)
        grid.pack(fill="x", padx=10)
        buttons = [
            ("保存配置", self.on_save),
            ("一键安装依赖", self.on_install_deps),
            ("启动桥接", self.on_start_bridge),
            ("停止桥接", self.on_stop_bridge),
            ("测试一句", self.on_test),
            ("打开原桥接界面", self.on_open_old_gui),
            ("健康检查", self.on_health),
            ("打开桥接目录", lambda: self._open_dir(self.bridge.dir)),
            ("切换桥接目录", self.on_switch_bridge_dir),
        ]
        for i, (t, cb) in enumerate(buttons):
            r, c = divmod(i, 4)
            ttk.Button(grid, text=t, command=cb).grid(row=r, column=c, padx=4, pady=6, sticky="ew")
        for i in range(4):
            grid.columnconfigure(i, weight=1)

        pathbox = ttk.LabelFrame(f, text=" 环境 ")
        pathbox.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self.txt_bridge = ScrolledText(pathbox, height=6, wrap="word")
        self.txt_bridge.pack(fill="both", expand=True, padx=8, pady=8)
        self.txt_bridge.configure(state="disabled")
        self._bridge_write("桥接目录：%s" % self.bridge.dir)

    def _bridge_write(self, text):
        self.txt_bridge.configure(state="normal")
        self.txt_bridge.insert("end", text + "\n")
        self.txt_bridge.configure(state="disabled")

    # ---- AstrBot
    def _tab_astrbot(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text=" AstrBot ")

        box = ttk.LabelFrame(f, text=" 根目录 ")
        box.pack(fill="x", padx=10, pady=(10, 6))
        self.v_aroot = tk.StringVar(value=self.cfg.get("astrbot_root", ""))
        row = ttk.Frame(box)
        row.pack(fill="x", padx=10, pady=8)
        ttk.Entry(row, textvariable=self.v_aroot).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="浏览", width=6,
                   command=lambda: self._pick_dir(self.v_aroot)).pack(side="left", padx=4)
        ttk.Button(row, text="自动检测实例", width=12,
                   command=self.on_detect_astrbot).pack(side="left")

        grid = ttk.Frame(f)
        grid.pack(fill="x", padx=10, pady=6)
        buttons = [("启动 AstrBot", self.on_start_astrbot),
                   ("打开 WebUI", lambda: webbrowser.open(
                       self.v_url.get().strip() or "http://127.0.0.1:6185")),
                   ("刷新状态", self.on_refresh_astrbot)]
        for i, (t, cb) in enumerate(buttons):
            ttk.Button(grid, text=t, command=cb).grid(row=0, column=i, padx=4, pady=4, sticky="ew")
        for i in range(3):
            grid.columnconfigure(i, weight=1)

        box2 = ttk.LabelFrame(f, text=" 探测结果 ")
        box2.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self.txt_astr = ScrolledText(box2, height=12, wrap="word")
        self.txt_astr.pack(fill="both", expand=True, padx=8, pady=8)
        self.txt_astr.configure(state="disabled")

    def _astr_write(self, text):
        self.txt_astr.configure(state="normal")
        self.txt_astr.insert("end", text + "\n")
        self.txt_astr.see("end")
        self.txt_astr.configure(state="disabled")

    # ---- 精灵包
    def _tab_sprite(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text=" 精灵包 ")

        box = ttk.LabelFrame(f, text=" 精灵包目录（里面应有 game/mod_assets 或 *.gift） ")
        box.pack(fill="x", padx=10, pady=(10, 6))
        self.v_pack = tk.StringVar(value=self.cfg.get("spritepack_src", ""))
        row = ttk.Frame(box)
        row.pack(fill="x", padx=10, pady=8)
        ttk.Entry(row, textvariable=self.v_pack).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="浏览", width=6,
                   command=lambda: self._pick_dir(self.v_pack)).pack(side="left", padx=4)

        grid = ttk.Frame(f)
        grid.pack(fill="x", padx=10, pady=6)
        buttons = [("预览（不写入）", self.on_preview_pack),
                   ("安装到 MAS", self.on_install_pack),
                   ("打开礼物目录", lambda: self._open_dir(
                       os.path.join(self.v_mas.get().strip(), "AvailableGift"))),
                   ("打开安装记录目录", lambda: self._open_dir(BASE))]
        for i, (t, cb) in enumerate(buttons):
            ttk.Button(grid, text=t, command=cb).grid(row=0, column=i, padx=4, pady=4, sticky="ew")
        for i in range(4):
            grid.columnconfigure(i, weight=1)

        box2 = ttk.LabelFrame(f, text=" 结果 ")
        box2.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self.txt_pack = ScrolledText(box2, height=14, wrap="word")
        self.txt_pack.pack(fill="both", expand=True, padx=8, pady=8)
        self.txt_pack.configure(state="disabled")

    def _pack_write(self, text):
        self.txt_pack.configure(state="normal")
        self.txt_pack.insert("end", text + "\n")
        self.txt_pack.see("end")
        self.txt_pack.configure(state="disabled")

    # ---- 诊断
    def _tab_diag(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text=" 诊断 ")

        grid = ttk.Frame(f)
        grid.pack(fill="x", padx=10, pady=(10, 6))
        buttons = [("网络与端口检测", self.on_net_check),
                   ("导出诊断报告", self.on_export_report),
                   ("清空日志", self.on_clear_log)]
        for i, (t, cb) in enumerate(buttons):
            ttk.Button(grid, text=t, command=cb).grid(row=0, column=i, padx=4, pady=4, sticky="ew")
        for i in range(3):
            grid.columnconfigure(i, weight=1)

        box = ttk.LabelFrame(f, text=" 检测结果 ")
        box.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self.txt_diag = ScrolledText(box, height=20, wrap="word")
        self.txt_diag.pack(fill="both", expand=True, padx=8, pady=8)
        self.txt_diag.configure(state="disabled")

    def _diag_write(self, text):
        self.txt_diag.configure(state="normal")
        self.txt_diag.insert("end", text + "\n")
        self.txt_diag.see("end")
        self.txt_diag.configure(state="disabled")

    # ---------------------------------------------------------- 日志

    def _build_log(self):
        frm = ttk.LabelFrame(self.root, text=" ♡ 日志 ")
        frm.pack(fill="both", expand=False, padx=12, pady=(0, 10))
        self.txt_log = ScrolledText(frm, height=9, wrap="word")
        self.txt_log.pack(fill="both", expand=True, padx=6, pady=6)
        style_text(self.txt_log)
        self.txt_log.configure(state="disabled")

    def log(self, msg):
        self.log_queue.append("[%s] %s" % (time.strftime("%H:%M:%S"), msg))

    def _drain_log(self):
        if self.log_queue:
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", "\n".join(self.log_queue) + "\n")
            lines = int(self.txt_log.index("end-1c").split(".")[0])
            if lines > LOG_LIMIT:
                self.txt_log.delete("1.0", "%d.0" % (lines - LOG_LIMIT))
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")
            self.log_queue = []
        self.root.after(200, self._drain_log)

    def on_clear_log(self):
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    # ---------------------------------------------------------- 小工具

    def _pick_dir(self, var):
        d = filedialog.askdirectory(initialdir=var.get() or "C:\\")
        if d:
            var.set(d)

    def _pick_mas(self):
        d = filedialog.askdirectory(initialdir=self.v_mas.get() or "C:\\")
        if d:
            self.v_mas.set(d)
            self.on_refresh_game()

    def _open_dir(self, path):
        if not path or not os.path.isdir(path):
            messagebox.showinfo("打不开", "目录不存在：\n%s" % (path or "（空）"))
            return
        try:
            os.startfile(path)  # noqa: only on Windows
        except Exception:
            webbrowser.open("file:///" + path.replace("\\", "/"))

    # ---------------------------------------------------------- 状态轮询

    def _poll_status(self):
        mas = self.v_mas.get().strip()
        url = self.v_url.get().strip()
        port = to_int(self.v_port.get(), 8765)

        def work():
            ok_mas = is_mas_dir(mas)
            ok_cn, _hint = cn_state(mas) if ok_mas else (False, "")
            bridge_up = port_open(port)
            astr_up = port_open(port_from_url(url))
            self.root.after(0, lambda: self._apply_status(
                ok_mas, ok_cn, bridge_up, astr_up))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(4000, self._poll_status)

    def _apply_status(self, ok_mas, ok_cn, bridge_up, astr_up):
        self._set_state("mas", ok_mas, "游戏  %s" % ("就绪" if ok_mas else "未定位"))
        self._set_state("cn", ok_cn, "汉化  %s" % ("已装" if ok_cn else "未见"))
        self._set_state("bridge", bridge_up, "桥接  %s" % ("在线" if bridge_up else "未运行"))
        self._set_state("astr", astr_up, "AstrBot  %s" % ("在线" if astr_up else "离线"))

    # ---------------------------------------------------------- 体检

    def on_doctor(self):
        self.txt_home.configure(state="normal")
        self.txt_home.delete("1.0", "end")
        self.txt_home.configure(state="disabled")
        self.log("开始体检……")

        def work():
            lines = []

            def w(t):
                lines.append(t)
                self.root.after(0, lambda: self._home_write(t))

            mas = self.v_mas.get().strip()
            w("【1】MAS 游戏")
            if is_mas_dir(mas):
                st = mas_stats(mas)
                w("  ✓ %s" % mas)
                w("    礼物分类 %s 个 / 礼物 %s 件 / 子模组 %s"
                  % (st.get("gift_cats", 0), st.get("gifts", 0),
                     "、".join(st.get("submods") or []) or "无"))
            else:
                w("  ✗ 未定位到 MAS。点「游戏与汉化 → 自动检测」，或手动选到 DDLC.exe 所在那层。")

            w("")
            w("【2】汉化")
            ok, hint = cn_state(mas)
            if ok:
                w("  ✓ 已汉化：%s" % hint)
            else:
                w("  ○ %s" % hint)
                w("    要中文：本页「下载并安装汉化补丁」，或「打开汉化网盘」下整合包。")

            w("")
            w("【3】桥接")
            b = self.bridge
            w("  目录：%s" % b.dir)
            w("  %s 虚拟环境" % ("✓" if b.ready() else "✗ 缺 .venv（点「一键安装依赖」）"))
            w("  %s 依赖 fastapi/uvicorn/httpx" % ("✓" if b.deps_ok() else "✗ 未装齐"))
            w("  %s 进程" % ("✓ 运行中" if b.running() else "○ 未启动"))

            w("")
            w("【4】AstrBot")
            ap = port_from_url(self.v_url.get().strip())
            w("  %s 端口 %d %s" % ("✓" if port_open(ap) else "○", ap,
                                  "在线" if port_open(ap) else "未监听"))

            w("")
            w("【5】子模组")
            for n in ("MonikaAstrBot", "MonikaSweetTalk"):
                w("  %s：%s" % (n, submod_state(mas, n) if is_mas_dir(mas) else "无 MAS"))
            w("")
            w("体检结束。缺的项按上面提示点对应按钮。")

        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------- 游戏页

    def on_detect_mas(self):
        cur = self.v_mas.get().strip()
        self.log("扫描 MAS 目录……")

        def work():
            found, scanned = find_mas([cur] if cur and os.path.isdir(cur) else [])
            self.root.after(0, lambda: self._apply_mas(found, scanned, cur))

        threading.Thread(target=work, daemon=True).start()

    def _apply_mas(self, found, scanned, cur):
        self.log("扫了 %d 个目录，找到 %d 个 MAS" % (scanned, len(found)))
        if not found:
            self._set_state("mas", False, "游戏  未定位")
            messagebox.showinfo("没找到 MAS",
                                "常见位置都没找到。请用「浏览」手动选到 DDLC.exe 所在那层。")
            return
        picked = cur if cur in found else found[0]
        self.v_mas.set(picked)
        self.cfg["mas_root"] = picked
        save_cfg(self.cfg)
        self.on_refresh_game()
        if len(found) > 1:
            self.log("另外还有：%s" % "；".join(found[1:]))

    def on_refresh_game(self):
        mas = self.v_mas.get().strip()
        self.txt_game.configure(state="normal")
        self.txt_game.delete("1.0", "end")
        self.txt_game.configure(state="disabled")
        if not is_mas_dir(mas):
            self._home_write("当前路径不像 MAS：%s" % (mas or "（空）"))
            self._set_state("mas", False, "游戏  未定位")
            return
        self.cfg["mas_root"] = mas
        save_cfg(self.cfg)
        st = mas_stats(mas)
        ok_cn, hint = cn_state(mas)
        lines = [
            "目录：%s" % mas,
            "DDLC.exe：%s" % ("存在" if os.path.isfile(st.get("exe", "")) else "缺失"),
            "汉化：%s（%s）" % ("已装" if ok_cn else "未见", hint),
            "礼物：%s 个分类 / %s 件" % (st.get("gift_cats", 0), st.get("gifts", 0)),
            "子模组：%s" % ("、".join(st.get("submods") or []) or "无"),
            "MasInstaller.exe：%s" % ("有" if st.get("installer") else "没有"),
        ]
        self.txt_game.configure(state="normal")
        self.txt_game.insert("end", "\n".join(lines))
        self.txt_game.configure(state="disabled")
        self._set_state("mas", True, "游戏  就绪")
        self._set_state("cn", ok_cn, "汉化  %s" % ("已装" if ok_cn else "未见"))
        self.log("已载入 MAS：%s" % mas)

    def on_launch_game(self):
        mas = self.v_mas.get().strip()
        if not is_mas_dir(mas):
            messagebox.showwarning("先定位 MAS", "还没找到 MAS 目录。")
            return
        exe = os.path.join(mas, "DDLC.exe")
        try:
            subprocess.Popen([exe], cwd=mas, creationflags=DETACHED)
            self.log("已启动游戏：%s" % exe)
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc))

    def _ask_new_folder(self):
        parent = filedialog.askdirectory(
            title="选一个文件夹，会在里面新建 MonikaAfterStory（能放 300MB 以上）",
            initialdir=os.path.splitdrive(self.v_mas.get() or "C:\\")[0] + "\\")
        if not parent:
            return ""
        target = os.path.join(parent, "MonikaAfterStory")
        if os.path.isdir(target) and os.listdir(target):
            if not messagebox.askyesno(
                    "目录已有内容",
                    "%s 不是空文件夹。\n继续会把新文件解压进去（同名覆盖），可能弄乱现有游戏。\n\n"
                    "建议换个空文件夹。仍要继续吗？" % target):
                return ""
        return target

    def on_download_mas(self):
        mas = self.v_mas.get().strip()
        if is_mas_dir(mas):
            ans = messagebox.askyesnocancel(
                "装到哪？",
                "现在已定位到游戏：\n%s\n\n"
                "【是】只下 MAS 的 Mod 包，直接合并进这个目录\n"
                "　　约 239 MB，不新建文件夹，只备份会被覆盖的文件，不动存档\n\n"
                "【否】下完整包（自带 DDLC 本体，约 282 MB），装到新文件夹\n\n"
                "【取消】不装" % mas)
            if ans is None:
                return
            if ans:
                target, mode = mas, "mod"
            else:
                target, mode = self._ask_new_folder(), "base"
                if not target:
                    return
        else:
            ans = messagebox.askyesnocancel(
                "装 MAS",
                "这台电脑上已经有 DDLC / MAS 了吗？\n\n"
                "【是】选一个已有的 DDLC 文件夹，只把 MAS 的 Mod 文件装进去\n"
                "　　约 239 MB，不新建文件夹（适合你已经有游戏本体的情况）\n\n"
                "【否】下完整包（自带 DDLC 本体，约 282 MB），装到新文件夹\n\n"
                "【取消】不装")
            if ans is None:
                return
            if ans:
                target = filedialog.askdirectory(
                    title="选已有的 DDLC 游戏目录（里面要有 DDLC.exe 或 game 文件夹）",
                    initialdir=os.path.splitdrive(mas or "C:\\")[0] + "\\")
                if not target:
                    return
                target = os.path.normpath(target)
                if not (os.path.isfile(os.path.join(target, "DDLC.exe"))
                        or os.path.isdir(os.path.join(target, "game"))):
                    if not messagebox.askyesno(
                            "这个目录不太像",
                            "%s\n里面没有 DDLC.exe，也没有 game 文件夹。\n\n"
                            "如果选错了游戏可能打不开（原文件会备份到 _game_backup_*）。\n"
                            "仍然继续吗？" % target):
                        return
                mode = "mod"
            else:
                target, mode = self._ask_new_folder(), "base"
                if not target:
                    return

        def prog(msg):
            self.log(msg)

        def work():
            try:
                tag, root, notes = install_mas_bundle(target, prog, log=self.log, mode=mode)
                self.root.after(0, lambda: self._mas_ready(tag, root, mode, notes))
            except Exception as exc:
                self.log("MAS 安装失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror(
                    "安装失败",
                    "%s\n\n如果连不上 GitHub，可以到官方站点或论坛手动下载 zip，"
                    "解压后把 game 覆盖到游戏目录，或用「浏览」直接定位到 DDLC.exe 那层。" % exc))

        if mode == "mod":
            self.log("开始下载 MAS 的 Mod 包（约 239MB），将合并进：%s" % target)
        else:
            self.log("开始下载 MAS 完整包（约 282MB，走镜像，首次可能要几分钟）……")
        threading.Thread(target=work, daemon=True).start()

    def on_install_zip(self):
        """连不上 GitHub 时：自己用浏览器把 release 里的 zip 下好，从这里装。"""
        z = filedialog.askopenfilename(
            title="选已经下好的 MAS 安装包 zip", filetypes=[("zip", "*.zip")])
        if not z:
            return
        with zipfile.ZipFile(z) as zf:
            has_base = any(n.lower().endswith("ddlc.exe") for n in zf.namelist())
        mas = self.v_mas.get().strip()
        if has_base:
            mode = "base"
            target = self._ask_new_folder()
            if not target:
                return
        else:
            mode = "mod"
            if is_mas_dir(mas):
                target = mas
            else:
                target = filedialog.askdirectory(
                    title="选已有的 DDLC 游戏目录（纯 Mod 包要合并进去）")
                if not target:
                    return
                target = os.path.normpath(target)
        if not messagebox.askyesno(
                "确认安装",
                "包：%s\n类型：%s\n目标：%s\n\n开始吗？"
                % (os.path.basename(z), "自带 DDLC 本体" if has_base else "纯 Mod（合并）", target)):
            return

        def work():
            try:
                self.log("从本地 zip 安装：%s" % z)
                root, notes = unpack_bundle(z, target, has_base=has_base, log=self.log)
            except Exception as exc:
                self.log("安装失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("安装失败", str(exc)))
                return
            self.root.after(0, lambda: self._mas_ready("本地 zip", root, mode, notes))

        threading.Thread(target=work, daemon=True).start()

    def on_install_submods(self):
        mas = self.v_mas.get().strip()
        if not is_mas_dir(mas):
            if messagebox.askyesno("先定位 MAS", "还没定位到 MAS 游戏目录。现在去选一个？"):
                self.on_detect_mas()
            return
        if self.busy:
            self.log("已经有一个任务在跑。")
            return

        pick = ask_choice(self.root, "安装子模组", "从哪装？", [
            ("官方内置的两个（MonikaAstrBot / MonikaSweetTalk）",
             "包里自带的，适合第一次装。"),
            ("选一个 zip（别人做的子模组）",
             "自动识别 game\\Submods\\名字 或根目录就是子模组这两种结构。"),
            ("选一个文件夹（已经解压好的）",
             "指到子模组那一层，或者它的上一级都行，会自己找 .rpy。"),
        ])
        if pick is None:
            return

        if pick == 0:
            items = []
            for name in SUBMOD_NAMES:
                src = submod_source(name)
                if src:
                    cnt = sum(len(fs) for _, _, fs in os.walk(src))
                    items.append({"name": name, "src": src, "members": None, "count": cnt})
                else:
                    self.log("[!] 包里没有内置的子模组源：%s" % name)
            if not items:
                messagebox.showwarning("找不到源",
                                       "这个包里没带 submods 目录，换 zip 或文件夹那条路。")
                return
        else:
            if pick == 1:
                src = filedialog.askopenfilename(
                    title="选子模组 zip", filetypes=[("zip", "*.zip")])
            else:
                src = filedialog.askdirectory(title="选子模组文件夹")
            if not src:
                return
            try:
                items = submod_scan(src)
            except Exception as exc:
                messagebox.showerror("读不了这个包", str(exc))
                return
            if not items:
                messagebox.showwarning(
                    "没认出子模组",
                    "这个包里没有找到任何 .rpy。\n\n看过的结构：\n"
                    "· game\\Submods\\<名字>\\*.rpy\n"
                    "· <名字>\\*.rpy（直接打包的单个子模组）\n\n"
                    "如果你确定里面有，解压出来看看最外层是什么，再点「选一个文件夹」指到那一层。")
                return

        lines = []
        for it in items:
            state = submod_state(mas, it["name"])
            lines.append("· %s（%d 个文件）→ %s" % (it["name"], it["count"], state))
        if not messagebox.askyesno(
                "确认安装",
                "要装进：\n%s\\game\\Submods\\\n\n%s\n\n"
                "· 同名旧版会整目录备份成 *_bak_时间戳\n"
                "· 会删掉旧的 .rpyc，进游戏时重新编译\n"
                "· 不碰存档\n\n开始吗？" % (mas, "\n".join(lines))):
            return

        self.busy = True

        def work():
            try:
                res = install_submod_items(mas, items, log=self.log)
            except Exception as exc:
                self.busy = False
                self.log("装子模组失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("装子模组失败", str(exc)))
                return
            self.busy = False
            msg = "\n".join("· %s：%s" % (n, s) for n, s in res)
            self.root.after(0, self.on_refresh_game)
            self.root.after(0, lambda: messagebox.showinfo(
                "子模组已处理",
                "%s\n\n第一次进游戏会多等几秒（在编译）。\n"
                "如果是带对话的子模组，菜单里会多一项。" % msg))

        threading.Thread(target=work, daemon=True).start()

    def _mas_ready(self, tag, root, mode="base", notes=None):
        self.v_mas.set(root)
        self.cfg["mas_root"] = root
        save_cfg(self.cfg)
        self.on_refresh_game()
        if mode == "mod":
            title, head = "Mod 包已合并", "版本 %s\n已装进：%s\n（原文件备份在同目录 _game_backup_* 里）" % (tag, root)
        else:
            title, head = "MAS 本体已就绪", "版本 %s\n位置：%s" % (tag, root)
        if notes:
            messagebox.showwarning(
                "合并动到了汉化资源",
                "%s\n\n合并后发现：\n· %s\n\n"
                "建议马上点一次「下载并安装汉化补丁」把中文补回来（原来的 chs*.rpa 已被备份，"
                "重装只是重新覆盖一遍）。" % (head, "\n· ".join(notes)))
        if messagebox.askyesno(
                title,
                "%s\n\n要不要现在装汉化补丁（chs.rpa / chs_gui.rpa）？" % head):
            self.on_install_cn()
        if messagebox.askyesno(
                "最后一步：装子模组",
                "%s\n\n要不要现在把 MonikaAstrBot / MonikaSweetTalk 装进游戏？\n"
                "（装完进游戏，对话里就会多出「和莫妮卡聊聊天」）" % head):
            self.on_install_submods()

    def on_backup(self):
        mas = self.v_mas.get().strip()
        if not is_mas_dir(mas):
            messagebox.showwarning("先定位 MAS", "还没找到 MAS 目录。")
            return
        default = "MAS备份_%s.zip" % time.strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(
            title="保存备份", defaultextension=".zip", initialfile=default,
            initialdir=os.path.dirname(mas), filetypes=[("ZIP 压缩包", "*.zip")])
        if not path:
            return
        self.log("开始备份存档……")

        def work():
            try:
                n = backup_mas(mas, path, log=self.log)
                self.root.after(0, lambda: messagebox.showinfo(
                    "备份完成", "已备份 %d 个文件到：\n%s" % (n, path)))
            except Exception as exc:
                self.log("备份失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("备份失败", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def on_backup_full(self):
        mas = self.v_mas.get().strip()
        if not is_mas_dir(mas):
            messagebox.showwarning("先定位 MAS", "还没找到 MAS 目录。")
            return
        size = 0
        for cur, _d, files in os.walk(mas):
            for f in files:
                try:
                    size += os.path.getsize(os.path.join(cur, f))
                except Exception:
                    pass
        if not messagebox.askyesno(
                "备份整个游戏",
                "把 %s 整个目录打包（约 %s）。\n\n"
                "· 包含游戏本体、汉化、存档、子模组\n"
                "· 不包含以前的备份目录（_cn_backup_* / _game_backup_* / _submods_removed）\n"
                "· 文件多的时候要几分钟，进度看日志\n\n继续吗？" % (mas, human_size(size))):
            return
        default = "MAS整包_%s.zip" % time.strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(
            title="保存整包备份", defaultextension=".zip", initialfile=default,
            initialdir=os.path.dirname(mas), filetypes=[("ZIP 压缩包", "*.zip")])
        if not path:
            return
        self.log("开始整包备份（大约 %s）……" % human_size(size))

        def work():
            try:
                n = backup_game_full(mas, path, log=self.log)
                self.root.after(0, lambda: messagebox.showinfo(
                    "备份完成", "已打包 %d 个文件到：\n%s\n\n大小：%s"
                    % (n, path, human_size(os.path.getsize(path)))))
            except Exception as exc:
                self.log("整包备份失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("备份失败", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def on_open_saves(self):
        mas = self.v_mas.get().strip()
        if not is_mas_dir(mas):
            messagebox.showwarning("先定位 MAS", "还没找到 MAS 目录。")
            return
        dirs = mas_saves_dirs(mas)
        if not dirs:
            messagebox.showinfo(
                "还没有存档",
                "没找到存档目录。\n\nMAS 的存档在 %s\\game\\saves，"
                "要先进游戏存一次才会生成。\n\n要打开游戏目录自己看看吗？"
                % mas)
            self._open_dir(mas)
            return
        self._open_dir(dirs[0])
        self.log("已打开存档目录：%s" % dirs[0])

    def on_uninstall_submods(self):
        mas = self.v_mas.get().strip()
        if not is_mas_dir(mas):
            messagebox.showwarning("先定位 MAS", "还没找到 MAS 目录。")
            return
        names = installed_submods(mas)
        if not names:
            messagebox.showinfo("没有可卸的", "game\\Submods 里没有装任何子模组。")
            return

        opts = [("全部 %d 个" % len(names), "· " + " · ".join(names))]
        for n in names:
            opts.append((n, submod_state(mas, n)))
        pick = ask_choice(self.root, "卸载子模组", "要卸哪个？", opts)
        if pick is None:
            return
        targets = names if pick == 0 else [names[pick - 1]]
        if not messagebox.askyesno(
                "确认卸载",
                "要卸下：\n· %s\n\n"
                "它们会被挪到 %s\\_submods_removed\\名字_时间戳\\\n"
                "——不是删除，想恢复把文件夹挪回 game\\Submods 就行。\n"
                "存档不受影响。\n\n继续吗？" % ("\n· ".join(targets), mas)):
            return
        self.log("开始卸载子模组：%s" % "、".join(targets))

        def work():
            try:
                res = uninstall_submods(mas, targets, log=self.log)
            except Exception as exc:
                self.log("卸载失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("卸载失败", str(exc)))
                return
            msg = "\n".join("· %s：%s" % (n, s) for n, s in res)
            self.root.after(0, self.on_refresh_game)
            self.root.after(0, lambda: messagebox.showinfo(
                "已卸载", "%s\n\n进游戏就不会再加载它们了（对话菜单里那几项会消失）。" % msg))

        threading.Thread(target=work, daemon=True).start()

    def on_install_cn(self):
        mas = self.v_mas.get().strip()
        if not is_mas_dir(mas):
            messagebox.showwarning("先定位 MAS", "还没找到 MAS 目录。")
            return
        ok, hint = cn_state(mas)
        if ok and not messagebox.askyesno(
                "已经汉化过", "检测到已汉化（%s）。\n\n继续会下载最新补丁并覆盖，"
                "原有文件会先备份。要继续吗？\n\n提示：补丁版本必须和游戏本体版本匹配，"
                "版本不对可能导致游戏打不开。" % hint):
            return
        if not ok and not messagebox.askyesno(
                "安装汉化补丁",
                "将从 GitHub 下载最新汉化补丁并装进 %s。\n\n"
                "· 补丁是 chs.rpa 和 chs_gui.rpa 两个文件，放进 game 目录\n"
                "· 原有的同名文件会先备份到 _cn_backup_时间戳\n"
                "· 补丁版本必须和游戏本体版本匹配，否则可能打不开\n"
                "· 建议先点「备份存档」\n\n开始吗？" % mas):
            return

        def prog(msg):
            self.log(msg)

        def work():
            try:
                tag, n, bdir = install_cn_patch(mas, prog, log=self.log)
                self.root.after(0, lambda: self._cn_done(tag, n, bdir))
            except Exception as exc:
                self.log("汉化补丁安装失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror(
                    "安装失败",
                    "%s\n\n如果一直连不上 GitHub，点「打开联机汉化帖」手动下载补丁，"
                    "或直接下汉化整合包。" % exc))

        self.log("开始下载汉化补丁……")
        threading.Thread(target=work, daemon=True).start()

    def _cn_done(self, tag, n, bdir):
        self.on_refresh_game()
        extra = ("原文件备份：%s\n" % bdir) if bdir else ""
        messagebox.showinfo(
            "汉化补丁已安装",
            "补丁版本：%s\n写入 %d 个文件\n%s\n启动一次游戏让脚本重新编译。"
            % (tag, n, extra))

    def on_run_installer(self):
        mas = self.v_mas.get().strip()
        exe = os.path.join(mas, "MasInstaller.exe")
        if not os.path.isfile(exe):
            messagebox.showinfo("没有安装器", "这个目录里没有 MasInstaller.exe。")
            return
        try:
            subprocess.Popen([exe], cwd=mas)
            self.log("已启动 MasInstaller.exe")
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc))

    # ---------------------------------------------------------- 桥接页

    def on_save(self):
        cfg = dict(self.cfg)
        cfg.update({
            "mas_root": self.v_mas.get().strip(),
            "astrbot_root": self.v_aroot.get().strip(),
            "astrbot_base_url": self.v_url.get().strip().rstrip("/"),
            "astrbot_api_key": self.v_key.get().strip(),
            "astrbot_username": self.v_user.get().strip() or "monika_player",
            "port": to_int(self.v_port.get(), 8765),
            "max_reply_chars": to_int(self.v_chars.get(), 260),
            "history_limit": to_int(self.v_turns.get(), 8),
            "spritepack_src": self.v_pack.get().strip(),
            "bridge_dir": self.bridge.dir,
        })
        try:
            save_cfg(cfg)
            self.cfg = cfg
            self.bridge.write_cfg({
                "astrbot_base_url": cfg["astrbot_base_url"],
                "astrbot_api_key": cfg["astrbot_api_key"],
                "astrbot_username": cfg["astrbot_username"],
                "port": cfg["port"],
                "max_reply_chars": cfg["max_reply_chars"],
                "history_limit": cfg["history_limit"],
            })
            self.log("配置已保存（bifrost_config.json + bridge/config.json）")
            self._bridge_write("配置已保存到 %s 与 %s" % (CFG_PATH, self.bridge.cfg))
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc))

    def on_install_deps(self):
        if self.busy:
            self.log("已经有一个安装任务在跑。")
            return
        self.busy = True
        self.log("=" * 48)
        self.log("一键安装依赖开始")

        def work():
            try:
                self._deps_worker()
            finally:
                self.busy = False
                self.root.after(0, self._refresh_bridge_info)

        threading.Thread(target=work, daemon=True).start()

    def _deps_worker(self):
        b = self.bridge
        if not os.path.isdir(b.dir):
            self.log("[!] 桥接目录不存在：%s" % b.dir)
            self.log("    把 exe 放到项目根目录（和 bridge 文件夹同级），"
                     "或点「切换桥接目录」手动指定。")
            return
        if not b.ready():
            vendor = host_python()
            if not vendor:
                self.log("[1/2] 找不到能建虚拟环境的 Python（装 Python 3.10+）")
                return
            self.log("[1/2] 用 %s 创建 .venv ……" % vendor)
            rc = run_stream([vendor, "-m", "venv", ".venv"], b.dir, self.log)
            if rc != 0 or not b.ready():
                self.log("[1/2] 虚拟环境创建失败（%s）" % rc)
                return
            self.log("[1/2] 虚拟环境就绪")
        else:
            self.log("[1/2] 虚拟环境已存在，跳过")

        if b.deps_ok():
            self.log("[2/2] 依赖已装好，跳过")
            self.log("完成。")
            return
        if not os.path.isfile(b.req):
            self.log("[2/2] 找不到 requirements.txt")
            return
        for url, label in PIP_MIRRORS:
            cmd = [b.venv_py, "-m", "pip", "install", "-r", "requirements.txt",
                   "--disable-pip-version-check", "--timeout", "30"]
            if url:
                host = url.split("//", 1)[1].split("/", 1)[0]
                cmd += ["-i", url, "--trusted-host", host]
            self.log("[2/2] 用%s安装依赖……" % label)
            rc = run_stream(cmd, b.dir, self.log, timeout=1800)
            if rc == 0 and b.deps_ok():
                self.log("[2/2] 依赖安装完成")
                self.log("完成。")
                return
            self.log("[2/2] %s 失败（%s），换下一个源" % (label, rc))
        self.log("[2/2] 所有源都失败，手动执行：")
        self.log('  "%s" -m pip install -r requirements.txt' % b.venv_py)

    def _refresh_bridge_info(self):
        b = self.bridge
        self.txt_bridge.configure(state="normal")
        self.txt_bridge.delete("1.0", "end")
        self.txt_bridge.configure(state="disabled")
        self._bridge_write("桥接目录：%s" % b.dir)
        self._bridge_write("虚拟环境：%s" % ("就绪" if b.ready() else "缺失"))
        self._bridge_write("依赖：%s" % ("齐全" if b.deps_ok() else "未齐全"))
        self._bridge_write("进程：%s" % ("运行中" if b.running() else "未启动"))

    def on_switch_bridge_dir(self):
        d = filedialog.askdirectory(title="选桥接目录（里面应有 main.py）",
                                    initialdir=self.bridge.dir)
        if not d:
            return
        if not os.path.isfile(os.path.join(d, "main.py")):
            if not messagebox.askyesno("目录可能不对", "这里没有 main.py，仍要用它吗？"):
                return
        self.bridge = Bridge(d)
        self.cfg["bridge_dir"] = d
        save_cfg(self.cfg)
        self._refresh_bridge_info()
        self.log("桥接目录已切换到：%s" % d)

    def on_start_bridge(self):
        self.on_save()
        ok, msg = self.bridge.start(to_int(self.v_port.get(), 8765), self.log)
        self.log(("桥接：" + msg) if ok else ("桥接启动失败：" + msg))
        if not ok:
            messagebox.showerror("启动失败", msg)

    def on_stop_bridge(self):
        ok, msg = self.bridge.stop()
        self.log(msg)

    def on_health(self):
        port = to_int(self.v_port.get(), 8765)

        def work():
            try:
                data = http_json("http://127.0.0.1:%d/api/health" % port, timeout=8)
                self.log("健康检查：%s" % json.dumps(data, ensure_ascii=False))
            except Exception as exc:
                self.log("健康检查失败：%s" % exc)

        threading.Thread(target=work, daemon=True).start()

    def on_test(self):
        port = to_int(self.v_port.get(), 8765)
        if not port_open(port):
            messagebox.showwarning("桥接没开", "先点「启动桥接」。")
            return

        bcfg = self.bridge.read_cfg()
        if not str(bcfg.get("astrbot_api_key") or "").strip() and not bcfg.get("mock_mode"):
            messagebox.showwarning(
                "还差一个 API Key",
                "桥接里没有填 AstrBot 的 API Key，所以这句一发出去就会被拒。\n\n"
                "拿 Key 的地方：AstrBot WebUI → 设置 → OpenAPI → 创建 API Key\n"
                "（至少勾选 chat 权限，创建后那串字符只显示一次，复制好）\n\n"
                "拿到后回到 Bifrost 的「AstrBot」页签，粘进「API Key」框，"
                "点「保存配置」，再点「启动桥接」，然后重新测试。\n\n"
                "只是想先看看链路通不通？也可以在配置里把 mock_mode 打开，"
                "不连 AstrBot 直接回假消息。")
            self.log("测试中止：桥接配置里 astrbot_api_key 为空（%s）" % self.bridge.cfg)
            return

        def work():
            try:
                res = http_json("http://127.0.0.1:%d/api/mas/chat" % port,
                                {"session_id": "gui-test",
                                 "user_text": "在吗？说一句给我听",
                                 "player_name": "Player"}, timeout=90)
                text = res.get("text", "")
                emo = res.get("emotion") or "（无）"
                self.log("测试成功 · 情绪=%s" % emo)
                self.root.after(0, lambda: messagebox.showinfo(
                    "链路正常", "情绪：%s\n\n回复：\n%s" % (emo, text)))
            except Exception as exc:
                self.log("测试失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("测试失败", str(exc)))

        self.log("发送测试消息……")
        threading.Thread(target=work, daemon=True).start()

    def on_open_old_gui(self):
        gui = os.path.join(self.bridge.dir, "bridge_gui.py")
        if not os.path.isfile(gui):
            messagebox.showinfo("没有原界面", "没找到 bridge_gui.py")
            return
        py = host_python()
        if not py:
            messagebox.showerror("缺 Python", "找不到带 tkinter 的 Python")
            return
        subprocess.Popen([py, gui], cwd=self.bridge.dir, creationflags=DETACHED)

    # ---------------------------------------------------------- AstrBot 页

    def on_detect_astrbot(self):
        root_dir = self.v_aroot.get().strip() or guess_astrbot_root()
        if not root_dir:
            messagebox.showwarning("没找到", "没自动找到 AstrBot 根目录，手动选一下。")
            return
        self.v_aroot.set(root_dir)
        insts = find_instances(root_dir)
        self._astr_write("根目录：%s" % root_dir)
        if not insts:
            self._astr_write("没有带 core/main.py 的实例。")
            return
        picked, port = None, None
        for inst in insts:
            p = read_dashboard_port(inst)
            if p and port_open(p):
                picked, port = inst, p
                break
        if picked is None:
            picked = insts[0]
            port = read_dashboard_port(picked) or 6185
        self.astr_instance = picked
        self.v_url.set("http://127.0.0.1:%d" % port)
        self._astr_write("选中实例：%s" % picked)
        self._astr_write("WebUI 端口：%d（%s）" % (port, "在线" if port_open(port) else "未监听"))
        prefix, kname = read_key_hint(picked)
        if prefix:
            self._astr_write("检测到已存 Key：%s，前缀 %s…（AstrBot 只存哈希，"
                             "完整 Key 拿不回来，需要的话去面板重新生成）" % (kname or "未命名", prefix))
        else:
            self._astr_write("没读到 API Key 记录，去面板「API Key」页生成一个。")
        self.cfg["astrbot_root"] = root_dir
        self.cfg["astrbot_base_url"] = self.v_url.get()
        save_cfg(self.cfg)

    def on_start_astrbot(self):
        inst = self.astr_instance
        if not inst:
            insts = find_instances(self.v_aroot.get().strip())
            inst = insts[0] if insts else ""
        if not inst:
            messagebox.showwarning("没有实例", "先点「自动检测实例」。")
            return
        py = os.path.join(inst, "venv", "Scripts", "python.exe")
        main_py = os.path.join(inst, "core", "main.py")
        if not os.path.isfile(py):
            messagebox.showerror("缺少 venv", "实例里没有 venv\\Scripts\\python.exe")
            return
        port = read_dashboard_port(inst)
        if port and port_open(port):
            self.log("AstrBot 已在 :%d 运行" % port)
            return
        try:
            self.astr_proc = subprocess.Popen([py, main_py], cwd=os.path.join(inst, "core"),
                                              stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL,
                                              creationflags=DETACHED)
            self.log("已拉起 AstrBot（PID %d）" % self.astr_proc.pid)
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc))

    def on_refresh_astrbot(self):
        url = self.v_url.get().strip()
        port = port_from_url(url)
        self._astr_write("AstrBot 地址：%s" % url)
        self._astr_write("端口 %d：%s" % (port, "在线" if port_open(port) else "未监听"))

    # ---------------------------------------------------------- 精灵包页

    def on_preview_pack(self):
        self._pack_run(dry_run=True)

    def on_install_pack(self):
        self._pack_run(dry_run=False)

    def _pack_run(self, dry_run):
        src = self.v_pack.get().strip()
        mas = self.v_mas.get().strip()
        if not src or not os.path.isdir(src):
            messagebox.showwarning("先选目录", "请选择精灵包目录。")
            return
        if not is_mas_dir(mas):
            messagebox.showwarning("先定位 MAS", "请先定位 MAS 目录。")
            return
        self.txt_pack.configure(state="normal")
        self.txt_pack.delete("1.0", "end")
        self.txt_pack.configure(state="disabled")
        self.log("扫描精灵包：%s" % src)

        def work():
            try:
                added, skipped, errors = spritepack_install(
                    src, mas, dry_run=dry_run, log=self.log)
                w = lambda t: self.root.after(0, lambda: self._pack_write(t))
                w("源：%s" % src)
                w("目标：%s" % mas)
                w("新增 %d，跳过 %d，失败 %d%s"
                  % (len(added), len(skipped), len(errors),
                     "（预览，未写入）" if dry_run else ""))
                for line in added[:60]:
                    w("  + " + line.replace(mas, "<MAS>"))
                if len(added) > 60:
                    w("  ... 另外 %d 个" % (len(added) - 60))
                for line in skipped[:15]:
                    w("  = 已存在 " + line.replace(mas, "<MAS>"))
                for line in errors:
                    w("  ! " + line)
                self.log("精灵包%s完成：新增 %d" % ("预览" if dry_run else "安装", len(added)))
            except Exception as exc:
                self.log("精灵包处理失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("失败", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------- 诊断页

    def on_net_check(self):
        self.txt_diag.configure(state="normal")
        self.txt_diag.delete("1.0", "end")
        self.txt_diag.configure(state="disabled")
        self.log("开始网络检测……")
        targets = [
            ("github.com", "https://github.com"),
            ("codeload.github.com", "https://codeload.github.com"),
            ("api.github.com", "https://api.github.com/rate_limit"),
            ("raw.githubusercontent.com", "https://raw.githubusercontent.com"),
            ("gh-proxy 镜像", "https://gh-proxy.com/https://github.com"),
            ("ghproxy.net 镜像", "https://ghproxy.net/https://github.com"),
            ("PyPI 清华源", "https://pypi.tuna.tsinghua.edu.cn/simple/"),
        ]

        def probe(url):
            t0 = time.time()
            try:
                req = urlrequest.Request(url, headers={"User-Agent": "Bifrost"})
                with urlrequest.urlopen(req, timeout=8) as r:
                    return True, r.status, time.time() - t0
            except HTTPError as exc:
                return True, exc.code, time.time() - t0
            except Exception as exc:
                return False, str(exc)[:60], time.time() - t0

        def work():
            for name, url in targets:
                ok, info, dt = probe(url)
                line = "%-24s %s  %s  (%.1fs)" % (
                    name, "✓" if ok else "✗", info, dt)
                self.log(line)
                self.root.after(0, lambda l=line: self._diag_write(l))
            port = to_int(self.v_port.get(), 8765)
            ap = port_from_url(self.v_url.get().strip())
            self.root.after(0, lambda: self._diag_write(""))
            self.root.after(0, lambda: self._diag_write(
                "本地端口：桥接 %d %s / AstrBot %d %s"
                % (port, "在线" if port_open(port) else "关闭",
                   ap, "在线" if port_open(ap) else "关闭")))
            self.root.after(0, lambda: self._diag_write(
                "Python：%s" % sys.version.split()[0]))
            self.root.after(0, lambda: self._diag_write(
                "虚拟环境：%s" % ("就绪" if self.bridge.ready() else "缺失")))

        threading.Thread(target=work, daemon=True).start()

    def on_export_report(self):
        default = "MAS诊断_%s.txt" % time.strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(title="导出诊断报告", defaultextension=".txt",
                                            initialfile=default,
                                            filetypes=[("文本", "*.txt")])
        if not path:
            return
        try:
            body = []
            body.append("%s v%s" % (APP_NAME, APP_VER))
            body.append("时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"))
            body.append("Python：%s" % sys.version.replace("\n", " "))
            body.append("程序目录：%s" % BASE)
            body.append("桥接目录：%s" % self.bridge.dir)
            body.append("MAS 目录：%s" % self.v_mas.get())
            body.append("AstrBot 地址：%s" % self.v_url.get())
            body.append("桥接端口：%s" % self.v_port.get())
            body.append("虚拟环境：%s" % ("就绪" if self.bridge.ready() else "缺失"))
            body.append("依赖：%s" % ("齐全" if self.bridge.deps_ok() else "未齐全"))
            body.append("")
            body.append("--- 日志 ---")
            body.append(self.txt_log.get("1.0", "end"))
            with io.open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(body))
            self.log("诊断报告已导出：%s" % path)
            messagebox.showinfo("已导出", path)
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))


# ====================================================================== 入口

def main():
    root = tk.Tk()
    try:
        apply_ddlc_theme(root)
    except Exception:
        pass
    app = BifrostApp(root)

    for arg in sys.argv[1:]:
        if arg.startswith("--tab="):
            try:
                root.update_idletasks()
                app.nb.select(int(arg.split("=", 1)[1]))
            except Exception:
                pass

    if "--selfcheck" in sys.argv:
        root.update_idletasks()
        root.update()
        msg = "selfcheck ok: widgets=%d tabs=%d bridge=%s" % (
            len(root.winfo_children()), app.nb.index("end"), app.bridge.dir)
        try:
            with io.open(os.path.join(BASE, "selfcheck.txt"), "w", encoding="utf-8") as f:
                f.write(msg)
        except Exception:
            pass
        try:
            print(msg)
        except Exception:
            pass
        root.destroy()
        return

    root.mainloop()


if __name__ == "__main__":
    main()
