# -*- coding: utf-8 -*-
"""
MAS × AstrBot 桥接器 · 图形控制台
------------------------------------
双击 start-gui.bat 运行，或用 python bridge_gui.py。做的事：

1. 一键安装：建虚拟环境、装依赖、找 MAS、复制子模组
2. 自动找到你的 AstrBot 实例，读出 WebUI 端口和 API Key，写进 config.json
3. 一键启动 / 停止 FastAPI 桥接
4. 实时显示 AstrBot、桥接、密钥、子模组四项状态
5. 内置「发一句测试」，不用开游戏就能验证链路
"""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from urllib import request as urlrequest
from urllib.error import URLError

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
except ImportError:
    print("这个 Python 没带 tkinter，请用 mas-llm-bridge\\.venv\\Scripts\\python.exe 运行")
    raise SystemExit(1)

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, "config.json")
VENV_PY = os.path.join(BASE, ".venv", "Scripts", "python.exe")
LOG_LIMIT = 800

DEFAULT_CFG = {
    "astrbot_base_url": "http://127.0.0.1:6185",
    "astrbot_api_key": "",
    "astrbot_username": "monika_player",
    "port": 8765,
    "max_reply_chars": 260,
    "history_limit": 8,
}


# ---------------------------------------------------------------- 基础工具

def to_int(value, default):
    try:
        text = str(value).strip()
        return int(text) if text else default
    except Exception:
        return default


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    if os.path.isfile(CFG_PATH):
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:
            pass
    return cfg


def save_cfg(cfg):
    with open(CFG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def port_open(port, host="127.0.0.1", timeout=0.6):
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


def http_json(url, payload=None, timeout=6):
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urlrequest.Request(url, data=data, headers=headers)
    with urlrequest.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def port_from_url(url, default=6185):
    try:
        tail = url.rstrip("/").rsplit(":", 1)[-1]
        return int(tail)
    except Exception:
        return default


# ---------------------------------------------------------------- AstrBot 探测

def guess_astrbot_root():
    """猜 AstrBot 安装根目录（就是里面有 instances 子目录的那一层）。"""
    names = ("AstrBot", "astrbot", "Program Files\\AstrBot",
             "Program Files (x86)\\AstrBot", "Tools\\AstrBot", "Apps\\AstrBot")
    for drive in "CDEFGHIJ":
        if not os.path.isdir(drive + ":\\"):
            continue
        for name in names:
            p = "%s:\\%s" % (drive, name)
            if os.path.isdir(os.path.join(p, "instances")):
                return p
    return ""


def find_instances(root):
    """在 AstrBot 根目录下找所有带 core/main.py 的实例。"""
    found = []
    inst_root = os.path.join(root, "instances")
    if not os.path.isdir(inst_root):
        return found
    for name in sorted(os.listdir(inst_root)):
        inst = os.path.join(inst_root, name)
        if os.path.isfile(os.path.join(inst, "core", "main.py")):
            found.append(inst)
    return found


def read_dashboard_port(inst):
    """读实例配置里的 dashboard 端口（优先 core/data）。"""
    for sub in ("core", ""):
        p = os.path.join(inst, sub, "data", "cmd_config.json")
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                port = (data.get("dashboard") or {}).get("port")
                if port:
                    return int(port), p
            except Exception:
                pass
    return None, None


def find_db(inst):
    """找实例的数据库（v4.30 叫 data_v4.db，老版本可能是 data.sqlite）。"""
    for sub in ("core", ""):
        d = os.path.join(inst, sub, "data")
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.endswith(".db") and ("data" in name.lower()):
                return os.path.join(d, name)
    return None


def read_key_hint(inst):
    """
    读出实例里已有 API Key 的「名称 + 前缀」。
    AstrBot v4.30 只存哈希，完整密钥拿不回来，所以这里只给提示。
    返回 (prefix, name) 或 (None, None)。
    """
    db = find_db(inst)
    if not db:
        return None, None
    tmp_dir = None
    try:
        # 数据库可能正被游戏/AstrBot 占用且有 WAL，复制一份再读，绝不碰原件
        import tempfile
        import shutil
        tmp_dir = tempfile.mkdtemp(prefix="masgui_")
        base = os.path.basename(db)
        for suffix in ("", "-wal", "-shm"):
            src = db + suffix
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(tmp_dir, base + suffix))
        conn = sqlite3.connect(os.path.join(tmp_dir, base))
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='api_keys'")
        if not cur.fetchone():
            conn.close()
            return None, None
        cols = [row[1] for row in cur.execute("PRAGMA table_info(api_keys)")]
        pcol = "key_prefix" if "key_prefix" in cols else None
        ncol = "name" if "name" in cols else None
        if not pcol:
            conn.close()
            return None, None
        sel = 'SELECT "%s", %s FROM api_keys ORDER BY rowid DESC LIMIT 1' % (
            pcol, '"%s"' % ncol if ncol else "''")
        row = cur.execute(sel).fetchone()
        conn.close()
        if row:
            return (str(row[0]) if row[0] else None), (str(row[1]) if len(row) > 1 and row[1] else None)
    except Exception:
        pass
    finally:
        if tmp_dir:
            try:
                import shutil
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except Exception:
                pass
    return None, None


# ---------------------------------------------------------------- MAS 探测

SKIP_DIRS = {"$recycle.bin", "system volume information", "windows", "appdata",
             "node_modules", ".git", "__pycache__", "steamlibrary"}


def is_mas_dir(path):
    """判断一个目录是不是 MAS（Monika After Story）安装目录。"""
    exe = os.path.join(path, "DDLC.exe")
    if not os.path.isfile(exe):
        return False
    game = os.path.join(path, "game")
    return (os.path.isdir(os.path.join(game, "mod_assets", "monika"))
            or os.path.isdir(os.path.join(game, "Submods")))


def mas_roots():
    """常见的游戏安装位置，用来扫盘。"""
    roots = []
    home = os.path.expanduser("~")
    for sub in ("Desktop", "Documents", "Downloads"):
        p = os.path.join(home, sub)
        if os.path.isdir(p):
            roots.append(p)
    for drive in "CDEFGHIJ":
        if not os.path.isdir(drive + ":\\"):
            continue
        for name in ("Games", "Game", "DDLC", "SteamLibrary", "steamapps",
                     "Program Files (x86)\\Steam\\steamapps\\common",
                     "Program Files\\Steam\\steamapps\\common"):
            p = "%s:\\%s" % (drive, name)
            if os.path.isdir(p):
                roots.append(p)
    return roots


def find_mas(extra_roots=None, max_dirs=5000):
    """在常见位置浅扫（最多 3 层）找 DDLC.exe + MAS 特征目录。"""
    roots = list(extra_roots or [])
    for r in mas_roots():
        if r not in roots:
            roots.append(r)
    found = []
    scanned = 0
    for root in roots:
        if not os.path.isdir(root):
            continue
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
    """看某个子模组装没装、编译没编译。"""
    base = os.path.join(mas_dir, "game", "Submods", name)
    rpy = os.path.join(base, name + ".rpy")
    rpyc = os.path.join(base, name + ".rpyc")
    if not os.path.isfile(rpy):
        return "未安装", base
    if not os.path.isfile(rpyc):
        return "待编译", base
    if os.path.getmtime(rpyc) < os.path.getmtime(rpy):
        return "待重新编译", base
    return "已装好", base


def submod_source(name):
    """找子模组的源码目录（仓库版 / 本地版两种位置都认）。"""
    parent = os.path.dirname(BASE)
    for cand in (
        os.path.join(parent, "submods", name),              # 仓库版：<repo>/submods/MonikaAstrBot
        os.path.join(BASE, "submod", "game", "Submods", name),
        os.path.join(parent, name, "game", "Submods", name),
        os.path.join(parent, "mas-llm-bridge", "submod", "game", "Submods", name),
    ):
        if os.path.isdir(cand):
            return cand
    return None


# ---------------------------------------------------------------- 一键安装

REQ_FILE = os.path.join(BASE, "requirements.txt")

# 依次尝试：清华 → 阿里 → 官方源（海外用户会自动跳过被墙的镜像）
PIP_MIRRORS = [
    ("https://pypi.tuna.tsinghua.edu.cn/simple", "清华镜像"),
    ("https://mirrors.aliyun.com/pypi/simple/", "阿里镜像"),
    ("", "PyPI 官方源"),
]

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def venv_py_path():
    return VENV_PY


def venv_ready():
    return os.path.isfile(VENV_PY) and os.path.isfile(
        os.path.join(BASE, ".venv", "pyvenv.cfg"))


def deps_ok():
    """桥接能不能 import 依赖（pip 装完后的最终验证）。"""
    if not venv_ready():
        return False
    try:
        r = subprocess.run(
            [VENV_PY, "-c", "import fastapi, uvicorn, httpx"],
            cwd=BASE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=60, creationflags=NO_WINDOW)
        return r.returncode == 0
    except Exception:
        return False


def run_stream(cmd, cwd, log, timeout=None):
    """跑一个命令，把输出逐行丢给 log()。返回退出码（失败给 -1）。"""
    try:
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True, bufsize=1, creationflags=NO_WINDOW)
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


def host_python():
    """建 venv 用的解释器：优先当前跑界面的这个，其次 PATH 里的 python。"""
    cands = []
    exe = sys.executable or ""
    # pythonw.exe 建 venv 也能用，但优先换成同目录的 python.exe，输出更全
    if exe.lower().endswith("pythonw.exe") and os.path.isfile(exe[:-1]):
        cands.append(exe[:-1])
    if exe:
        cands.append(exe)
    for name in ("python.exe", "python3.exe", "python"):
        p = shutil_which(name)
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


def shutil_which(name):
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


# ---------------------------------------------------------------- 主界面

class App(object):

    def __init__(self, root):
        self.root = root
        self.cfg = load_cfg()
        self.bridge_proc = None
        self.astr_proc = None
        self.astr_instance = tk.StringVar(value="")
        self.queue = []

        root.title("MAS × AstrBot 桥接器")
        root.geometry("880x640")
        root.minsize(780, 560)

        self._build_status()
        self._build_actions()
        self._build_config()
        self._build_log()

        self.log("控制台已启动。建议先点「自动检测·一键配置」。")
        self._poll_status()
        self._drain_log()

    # ---------- 界面搭建

    def _build_status(self):
        frm = ttk.LabelFrame(self.root, text=" 状态 ")
        frm.pack(fill="x", padx=10, pady=(10, 6))

        self.lbl_astr = ttk.Label(frm, text="● AstrBot  未知", foreground="#888")
        self.lbl_bridge = ttk.Label(frm, text="● 桥接  未运行", foreground="#888")
        self.lbl_key = ttk.Label(frm, text="● 密钥  未配置", foreground="#888")
        self.lbl_mas = ttk.Label(frm, text="● 子模组  未知", foreground="#888")
        for i, w in enumerate((self.lbl_astr, self.lbl_bridge, self.lbl_key, self.lbl_mas)):
            w.grid(row=0, column=i, padx=10, pady=8, sticky="w")
        for i in range(4):
            frm.columnconfigure(i, weight=1)

    def _build_actions(self):
        frm = ttk.Frame(self.root)
        frm.pack(fill="x", padx=10)
        btns = [
            ("一键安装", self.on_oneclick_install),
            ("自动检测 · 一键配置", self.on_autodetect),
            ("检测 MAS 目录", self.on_detect_mas),
            ("启动 AstrBot", self.on_start_astrbot),
            ("启动桥接", self.on_start_bridge),
            ("停止桥接", self.on_stop_bridge),
            ("安装·更新子模组", self.on_install_submod),
            ("测试一句", self.on_test),
            ("打开面板", self.on_open_dashboard),
        ]
        for i, (text, cb) in enumerate(btns):
            r, c = divmod(i, 4)
            ttk.Button(frm, text=text, command=cb).grid(row=r, column=c, padx=3, pady=4, sticky="ew")
        for i in range(4):
            frm.columnconfigure(i, weight=1)

    def _build_config(self):
        frm = ttk.LabelFrame(self.root, text=" 配置（保存后写入 config.json） ")
        frm.pack(fill="x", padx=10, pady=6)

        self.v_root = tk.StringVar(value=self.cfg.get("astrbot_root") or guess_astrbot_root())
        self.v_mas = tk.StringVar(value=self.cfg.get("mas_root", ""))
        self.v_url = tk.StringVar(value=self.cfg.get("astrbot_base_url", ""))
        self.v_key = tk.StringVar(value=self.cfg.get("astrbot_api_key", ""))
        self.v_user = tk.StringVar(value=self.cfg.get("astrbot_username", "monika_player"))
        self.v_port = tk.StringVar(value=str(self.cfg.get("port", 8765)))
        self.v_chars = tk.StringVar(value=str(self.cfg.get("max_reply_chars", 260)))
        self.v_turns = tk.StringVar(value=str(self.cfg.get("history_limit", 8)))

        rows = [
            ("MAS 目录", self.v_mas, True),
            ("AstrBot 根目录", self.v_root, True),
            ("AstrBot 地址", self.v_url, False),
            ("API Key", self.v_key, False),
            ("玩家名", self.v_user, False),
            ("桥接端口", self.v_port, False),
            ("回复字数上限", self.v_chars, False),
            ("记忆轮数", self.v_turns, False),
        ]
        for i, (label, var, is_dir) in enumerate(rows):
            r, c = divmod(i, 2)
            cell = ttk.Frame(frm)
            cell.grid(row=r, column=c, sticky="ew", padx=8, pady=4)
            ttk.Label(cell, text=label, width=12).pack(side="left")
            ent = ttk.Entry(cell, textvariable=var, show="*" if label == "API Key" else "")
            ent.pack(side="left", fill="x", expand=True)
            if is_dir:
                ttk.Button(cell, text="…", width=3,
                           command=lambda v=var: self._pick_dir(v)).pack(side="left", padx=2)
        frm.columnconfigure(0, weight=1)
        frm.columnconfigure(1, weight=1)
        ttk.Button(frm, text="保存配置", command=self.on_save).grid(
            row=4, column=0, columnspan=2, pady=(2, 8))

    def _build_log(self):
        frm = ttk.LabelFrame(self.root, text=" 日志 ")
        frm.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.txt = ScrolledText(frm, height=18, wrap="word")
        self.txt.pack(fill="both", expand=True, padx=6, pady=6)
        self.txt.configure(state="disabled")

    # ---------- 小工具

    def _pick_dir(self, var):
        d = filedialog.askdirectory(initialdir=var.get() or "C:\\")
        if d:
            var.set(d)

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        self.queue.append("[%s] %s" % (stamp, msg))

    def _drain_log(self):
        if self.queue:
            self.txt.configure(state="normal")
            self.txt.insert("end", "\n".join(self.queue) + "\n")
            lines = int(self.txt.index("end-1c").split(".")[0])
            if lines > LOG_LIMIT:
                self.txt.delete("1.0", "%d.0" % (lines - LOG_LIMIT))
            self.txt.see("end")
            self.txt.configure(state="disabled")
            self.queue = []
        self.root.after(250, self._drain_log)

    def _set_state(self, label, ok, text):
        color = "#2e7d32" if ok else "#9e9e9e"
        label.configure(text="● " + text, foreground=color)

    # ---------- 状态轮询

    def _poll_status(self):
        url = self.v_url.get().strip() or str(self.cfg.get("astrbot_base_url", ""))
        port = port_from_url(url)
        bridge_port = to_int(self.v_port.get(), 8765)
        key = self.v_key.get().strip()

        def work():
            astr_up = port_open(port)
            bridge_up = port_open(bridge_port)
            health = None
            if bridge_up:
                try:
                    health = http_json("http://127.0.0.1:%d/api/health" % bridge_port)
                except Exception:
                    health = None
            self.root.after(0, lambda: self._apply_status(astr_up, bridge_up, health, key))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(3000, self._poll_status)

    def _apply_status(self, astr_up, bridge_up, health, key):
        self._set_state(self.lbl_astr, astr_up,
                        "AstrBot  %s" % ("在线 :%d" % port_from_url(self.v_url.get()) if astr_up else "离线"))
        if bridge_up:
            extra = "吞吐 %d 会话" % health.get("sessions", 0) if isinstance(health, dict) else ""
            self._set_state(self.lbl_bridge, True, "桥接  在线 %s" % extra)
        else:
            self._set_state(self.lbl_bridge, False, "桥接  未运行")
        self._set_state(self.lbl_key, bool(key), "密钥  %s" % ("已配置" if key else "未配置"))

    # ---------- 一键安装

    def on_oneclick_install(self):
        """建虚拟环境 → 装依赖 → 找 MAS → 装子模组，一条龙。"""
        if getattr(self, "_installing", False):
            self.log("安装已经在跑，等它结束就好。")
            return
        self._installing = True
        self.log("=" * 50)
        self.log("一键安装开始：环境 → 依赖 → MAS → 子模组")
        threading.Thread(target=self._install_worker, daemon=True).start()

    def _install_worker(self):
        env_ok = False
        try:
            env_ok = self._step_venv() and self._step_pip()
        except Exception as exc:
            self.log("安装过程异常：%s" % exc)
        found = []
        try:
            self.log("扫描 MAS 安装目录（最多 3 层，可能要几秒）……")
            cur = self.v_mas.get().strip()
            found, scanned = find_mas([cur] if cur and os.path.isdir(cur) else [])
            self.log("扫了 %d 个目录，找到 %d 个 MAS。" % (scanned, len(found)))
        except Exception as exc:
            self.log("扫描 MAS 失败：%s" % exc)
        self.root.after(0, lambda: self._finish_install(env_ok, found))

    def _step_venv(self):
        if venv_ready():
            self.log("[1/3] 虚拟环境已存在，跳过。")
            return True
        vendor = host_python()
        if not vendor:
            self.log("[1/3] 没找到能创建虚拟环境的 Python。")
            self.log("      装 Python 3.10+（勾选 tcl/tk），或者：")
            self.log("      winget install -e --id Python.Python.3.12")
            return False
        self.log("[1/3] 用 %s 创建 .venv ……" % vendor)
        rc = run_stream([vendor, "-m", "venv", ".venv"], BASE, self.log)
        if rc != 0 or not venv_ready():
            self.log("[1/3] 创建虚拟环境失败（退出码 %s）。" % rc)
            return False
        self.log("[1/3] 虚拟环境就绪。")
        return True

    def _step_pip(self):
        if not os.path.isfile(REQ_FILE):
            self.log("[2/3] 没找到 requirements.txt，跳过依赖。")
            return True
        if deps_ok():
            self.log("[2/3] 依赖已装好，跳过。")
            return True
        for url, label in PIP_MIRRORS:
            cmd = [VENV_PY, "-m", "pip", "install", "-r", "requirements.txt",
                   "--disable-pip-version-check", "--timeout", "30"]
            if url:
                host = url.split("//", 1)[1].split("/", 1)[0]
                cmd += ["-i", url, "--trusted-host", host]
            self.log("[2/3] 用%s安装依赖（第一次要下几十 MB，慢点正常）……" % label)
            rc = run_stream(cmd, BASE, self.log, timeout=1800)
            if rc == 0 and deps_ok():
                self.log("[2/3] 依赖安装完成。")
                return True
            self.log("[2/3] %s没成功（退出码 %s），换下一个源。" % (label, rc))
        self.log("[2/3] 所有源都失败了，可以手动执行：")
        self.log("      .venv\\Scripts\\python.exe -m pip install -r requirements.txt")
        return False

    def _finish_install(self, env_ok, found):
        self._installing = False

        mas = self.v_mas.get().strip()
        if found:
            picked = mas if mas in found else found[0]
            self.v_mas.set(picked)
            mas = picked
            cfg = load_cfg()
            cfg["mas_root"] = picked
            try:
                save_cfg(cfg)
                self.cfg = cfg
            except Exception as exc:
                self.log("MAS 目录写配置失败：%s" % exc)
            self.log("MAS 目录：%s" % picked)
            if len(found) > 1:
                self.log("另外还发现：%s" % "；".join(found[1:]))

        if mas and is_mas_dir(mas):
            have = [n for n in ("MonikaAstrBot", "MonikaSweetTalk") if submod_source(n)]
            need = [n for n in have if submod_state(mas, n)[0] != "已装好"]
            if need:
                target = os.path.join(mas, "game", "Submods")
                if messagebox.askyesno(
                        "装子模组",
                        "把 %s 复制进游戏吗？\n\n%s\n\n只会覆盖同名文件，不动存档。"
                        % ("、".join(need), target)):
                    self._copy_submods(mas, need)
                else:
                    self.log("已跳过子模组复制，之后可以点「安装·更新子模组」。")
            else:
                self.log("子模组都在位，不用复制。")
                self._refresh_submod_label(mas)
        else:
            self.log("没定位到 MAS，子模组这步跳过；稍后点「检测 MAS 目录」再装也行。")

        self.log("-" * 50)
        if env_ok:
            self.log("环境就绪。接下来：①「自动检测·一键配置」②填 API Key ③「启动 AstrBot」④「启动桥接」")
        else:
            self.log("环境没装成，先看上面的报错；处理完再点一次「一键安装」。")
            messagebox.showwarning(
                "依赖没装好",
                "虚拟环境或依赖没装成功，日志里有具体命令和报错。\n"
                "最常见的两个原因：没装 Python，或者网络访问不了 pip 源。")

    def _copy_submods(self, mas, names):
        import shutil
        for name in names:
            src = submod_source(name)
            if not src:
                self.log("跳过 %s：找不到源码目录。" % name)
                continue
            dst = os.path.join(mas, "game", "Submods", name)
            try:
                if not os.path.isdir(dst):
                    shutil.copytree(src, dst)
                else:
                    for item in os.listdir(src):
                        s = os.path.join(src, item)
                        d = os.path.join(dst, item)
                        if os.path.isdir(s):
                            shutil.copytree(s, d, dirs_exist_ok=True)
                        else:
                            shutil.copy2(s, d)
                self.log("已安装 %s → %s" % (name, dst))
            except Exception as exc:
                self.log("安装 %s 失败：%s" % (name, exc))
                messagebox.showerror("安装失败", "%s：%s" % (name, exc))
        self._refresh_submod_label(mas)

    def _refresh_submod_label(self, mas):
        names = ("MonikaAstrBot", "MonikaSweetTalk")
        for name in names:
            self.log("  子模组 %s：%s" % (name, submod_state(mas, name)[0]))
        ok = all(submod_state(mas, n)[0] == "已装好" for n in names)
        self._set_state(self.lbl_mas, ok, "子模组  %s" % ("正常" if ok else "需处理"))
        if not ok:
            self.log("提示：显示「待编译」属正常，启动一次游戏就会生成 rpyc。")

    # ---------- 动作

    def on_autodetect(self):
        root_dir = self.v_root.get().strip() or guess_astrbot_root()
        if root_dir:
            self.v_root.set(root_dir)
        if not os.path.isdir(root_dir):
            messagebox.showwarning("找不到目录", "AstrBot 根目录不存在，先点右边的「…」选一下。")
            return
        insts = find_instances(root_dir)
        if not insts:
            messagebox.showwarning("没找到实例", "这个目录下没有带 core/main.py 的实例。")
            return

        picked, picked_port = None, None
        for inst in insts:
            port, _ = read_dashboard_port(inst)
            if port and port_open(port):
                picked, picked_port = inst, port
                break
        if picked is None:
            picked = insts[0]
            picked_port, _ = read_dashboard_port(picked)
            picked_port = picked_port or 6185

        self.astr_instance.set(picked)
        self.v_url.set("http://127.0.0.1:%d" % picked_port)

        prefix, kname = read_key_hint(picked)
        if not self.v_key.get().strip():
            if prefix:
                self.log("实例里有 Key「%s」，前缀 %s…——AstrBot 只存哈希，"
                         "完整密钥拿不回来，请在面板里重新生成一个贴进上面。" % (kname or "未命名", prefix))
            else:
                self.log("实例里没找到可用的 API Key，请到面板「API Key」页生成一个。")
        else:
            self.log("沿用 config.json 里已保存的 API Key。")

        self.log("检测到实例：%s" % picked)
        self.log("WebUI 端口：%d%s" % (picked_port, "" if port_open(picked_port) else "（当前没在监听）"))

        cfg = load_cfg()
        cfg.update({
            "astrbot_root": root_dir,
            "astrbot_base_url": self.v_url.get(),
            "astrbot_api_key": self.v_key.get(),
        })
        try:
            save_cfg(cfg)
            self.cfg = cfg
            self.log("配置已保存。")
        except Exception as exc:
            self.log("配置保存失败：%s" % exc)

    def on_save(self):
        cfg = load_cfg()
        cfg.update({
            "astrbot_root": self.v_root.get().strip(),
            "mas_root": self.v_mas.get().strip(),
            "astrbot_base_url": self.v_url.get().strip().rstrip("/"),
            "astrbot_api_key": self.v_key.get().strip(),
            "astrbot_username": self.v_user.get().strip() or "monika_player",
            "port": to_int(self.v_port.get(), 8765),
            "max_reply_chars": to_int(self.v_chars.get(), 260),
            "history_limit": to_int(self.v_turns.get(), 8),
        })
        try:
            save_cfg(cfg)
            self.cfg = cfg
            self.log("配置已保存到 config.json")
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc))

    def on_detect_mas(self):
        """扫盘找 MAS 安装目录，并顺手报告两个子模组的安装状态。"""
        current = self.v_mas.get().strip()
        self.log("开始扫描 MAS 安装目录（最多 3 层，可能需要几秒）……")

        def work():
            extra = [current] if current and os.path.isdir(current) else []
            found, scanned = find_mas(extra)
            self.root.after(0, lambda: self._apply_mas(found, scanned, current))

        threading.Thread(target=work, daemon=True).start()

    def _apply_mas(self, found, scanned, current):
        self.log("扫描了 %d 个目录，找到 %d 个 MAS。" % (scanned, len(found)))
        if not found:
            self._set_state(self.lbl_mas, False, "子模组  没找到 MAS")
            messagebox.showinfo(
                "没找到 MAS",
                "扫了常见位置（各盘 Games / Steam / 桌面 / 文档 / 下载）没找到。\n\n"
                "请用「MAS 目录」右边的「…」手动选到 DDLC.exe 所在的那一层。")
            return

        # 优先选已经是当前配置的那个，其次选带 Submods 的
        picked = current if current in found else found[0]
        self.v_mas.set(picked)
        cfg = load_cfg()
        cfg["mas_root"] = picked
        try:
            save_cfg(cfg)
            self.cfg = cfg
        except Exception as exc:
            self.log("写入配置失败：%s" % exc)

        self.log("MAS 目录：%s" % picked)
        states = []
        for name in ("MonikaAstrBot", "MonikaSweetTalk"):
            state, base = submod_state(picked, name)
            states.append("%s=%s" % (name, state))
            self.log("  子模组 %s：%s" % (name, state))
        ok = all(s.endswith("已装好") for s in states)
        self._set_state(self.lbl_mas, ok, "子模组  %s" % ("正常" if ok else "需处理"))
        if len(found) > 1:
            self.log("另外还发现：%s" % "；".join(found[1:]))

    def on_install_submod(self):
        mas = self.v_mas.get().strip()
        if not mas:
            messagebox.showwarning("先选目录", "先点「检测 MAS 目录」，或者手动选 MAS 目录。")
            return
        if not is_mas_dir(mas):
            messagebox.showwarning("目录不对", "这个目录不像 MAS（没有 DDLC.exe 或 game/Submods）。")
            return

        todo = []
        for name in ("MonikaAstrBot", "MonikaSweetTalk"):
            src = submod_source(name)
            if src:
                todo.append((name, src))
        if not todo:
            messagebox.showwarning("没有源码", "找不到子模组源码目录（submod\\game\\Submods\\…）。")
            return

        lines = "\n".join(["%s ← %s" % (n, s) for n, s in todo])
        if not messagebox.askyesno(
                "确认安装",
                "将把以下子模组复制到游戏里：\n\n%s\n\n目标：%s\n\n"
                "覆盖同名文件，不会动你的存档。" % (lines, os.path.join(mas, "game", "Submods"))):
            return

        self._copy_submods(mas, [n for n, _ in todo])

    def on_start_astrbot(self):
        inst = self.astr_instance.get().strip()
        if not inst:
            cats = find_instances(self.v_root.get().strip())
            inst = cats[0] if cats else ""
        if not inst:
            messagebox.showwarning("没有实例", "先点「自动检测·一键配置」。")
            return
        port, _ = read_dashboard_port(inst)
        if port and port_open(port):
            self.log("AstrBot 已经在 :%d 上跑着，不用重复启动。" % port)
            return
        py = os.path.join(inst, "venv", "Scripts", "python.exe")
        main_py = os.path.join(inst, "core", "main.py")
        if not os.path.isfile(py):
            messagebox.showerror("缺少 venv", "实例里没有 venv\\Scripts\\python.exe，无法启动。")
            return
        try:
            flags = 0
            if sys.platform == "win32":
                flags = 0x00000008  # DETACHED_PROCESS，避免跟着控制台一起关
            self.astr_proc = subprocess.Popen(
                [py, main_py],
                cwd=os.path.join(inst, "core"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            self.log("已拉起 AstrBot（PID %d），注意工作目录用 core，否则会读到空数据库。" % self.astr_proc.pid)
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc))

    def on_start_bridge(self):
        if self.bridge_proc and self.bridge_proc.poll() is None:
            self.log("桥接已经在跑（PID %d）。" % self.bridge_proc.pid)
            return
        if not os.path.isfile(VENV_PY):
            messagebox.showerror("缺少环境", "找不到 .venv\\Scripts\\python.exe。\n先点「一键安装」，或手动执行：\n"
                                    "python -m venv .venv && .venv\\Scripts\\pip install -r requirements.txt")
            return
        self.on_save()
        port = str(self.cfg.get("port", 8765))
        try:
            self.bridge_proc = subprocess.Popen(
                [VENV_PY, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", port],
                cwd=BASE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                bufsize=1,
                creationflags=0x08000000 if sys.platform == "win32" else 0,  # CREATE_NO_WINDOW
            )
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc))
            return
        self.log("桥接启动中：http://127.0.0.1:%s  （日志会逐行贴到下面）" % port)
        threading.Thread(target=self._pump_bridge_log, args=(self.bridge_proc,), daemon=True).start()

    def _pump_bridge_log(self, proc):
        try:
            for line in iter(proc.stdout.readline, ""):
                line = (line or "").rstrip()
                if line:
                    self.log("[bridge] " + line)
        except Exception:
            pass
        try:
            proc.stdout.close()
        except Exception:
            pass
        self.log("[bridge] 进程已退出，返回码 %s" % proc.poll())

    def on_stop_bridge(self):
        proc = self.bridge_proc
        if not proc or proc.poll() is not None:
            self.log("桥接没在运行。")
            return
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                proc.terminate()
            self.log("已停止桥接（PID %d）。" % proc.pid)
        except Exception as exc:
            self.log("停止失败：%s" % exc)

    def on_test(self):
        port = to_int(self.v_port.get(), 8765)
        if not port_open(port):
            messagebox.showwarning("桥接没开", "先点「启动桥接」。")
            return

        def work():
            try:
                res = http_json(
                    "http://127.0.0.1:%d/api/mas/chat" % port,
                    {"session_id": "gui-test", "user_text": "在吗？说一句给我听", "player_name": "Player"},
                    timeout=90,
                )
                text = res.get("text", "")
                emo = res.get("emotion") or "（无）"
                self.log("测试成功 · 情绪=%s\n回复：%s" % (emo, text))
                self.root.after(0, lambda: messagebox.showinfo(
                    "链路正常", "情绪：%s\n\n回复：\n%s" % (emo, text)))
            except URLError as exc:
                self.log("测试失败（网络）：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("测试失败", str(exc)))
            except Exception as exc:
                self.log("测试失败：%s" % exc)
                self.root.after(0, lambda: messagebox.showerror("测试失败", str(exc)))

        self.log("正在发测试消息……")
        threading.Thread(target=work, daemon=True).start()

    def on_open_dashboard(self):
        url = (self.v_url.get().strip() or "http://127.0.0.1:6185").rstrip("/")
        webbrowser.open(url)


def main():
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

