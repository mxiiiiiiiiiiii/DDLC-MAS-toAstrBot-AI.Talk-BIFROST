"""
MAS x AstrBot 桥接服务

MAS(Ren'Py)  <-- HTTP/JSON -->  本服务  <-- HTTP/SSE -->  AstrBot (POST /api/v1/chat)

本服务只做四件事：
1. 把 MAS 的同步请求转成 AstrBot 的对话请求（AstrBot 用 SSE 流式返回）
2. 把流式片段拼成一条完整回复
3. 剥掉 <think>、Markdown、表情/动作标签，限制长度，适配 MAS 对话框
4. 用稳定的 session_id 让 AstrBot 的上下文跟着 MAS 存档走

运行：python main.py
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ----------------------------------------------------------------------------
# 配置与状态
# ----------------------------------------------------------------------------

import os

BASE_DIR = Path(__file__).resolve().parent
_cfg_path = BASE_DIR / "config.json"
if not _cfg_path.is_file():
    # 没放 config.json 就先用模板跑起来（Key 依然能从环境变量给）
    _cfg_path = BASE_DIR / "config.example.json"
CFG: dict[str, Any] = json.loads(_cfg_path.read_text(encoding="utf-8"))

# 支持用环境变量覆盖密钥，避免把 Key 写进文件：set ASTRBOT_API_KEY=<你在面板生成的 Key>
_env_key = os.environ.get("ASTRBOT_API_KEY", "").strip()
if _env_key:
    CFG["astrbot_api_key"] = _env_key

# 环境变量可以临时打开联调模式，不用改 config.json
if os.environ.get("MAS_BRIDGE_MOCK", "").lower() in ("1", "true", "yes", "on"):
    CFG["mock_mode"] = True

DATA_DIR = BASE_DIR / CFG.get("data_dir", "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
STATE_PATH = DATA_DIR / "sessions.json"


def load_state() -> dict[str, dict[str, Any]]:
    if not STATE_PATH.exists():
        return {}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state: dict[str, dict[str, Any]]) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


STATE: dict[str, dict[str, Any]] = load_state()


def get_session(mas_session_id: Optional[str]) -> tuple[str, dict[str, Any]]:
    """返回 (mas_session_id, session_state)。session_state 里存 AstrBot 侧的会话 id。"""
    if not mas_session_id:
        mas_session_id = uuid.uuid4().hex

    session = STATE.get(mas_session_id)
    if session is None:
        session = create_session(mas_session_id)
        STATE[mas_session_id] = session
        save_state(STATE)

    return mas_session_id, session


def create_session(mas_session_id: str) -> dict[str, Any]:
    return {
        "astrbot_session_id": f"mas-{mas_session_id}",
        "history": [],
        "created_at": time.time(),
        "updated_at": time.time(),
    }


# ----------------------------------------------------------------------------
# 请求模型
# ----------------------------------------------------------------------------


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    user_text: str = Field(..., min_length=1, max_length=8000)
    player_name: Optional[str] = "Player"
    scene_state: Optional[str] = ""
    clear_history: bool = False


class ChatResponse(BaseModel):
    session_id: str
    text: str
    emotion: Optional[str] = None
    action: Optional[str] = None
    elapsed: float
    raw: Optional[str] = None


# ----------------------------------------------------------------------------
# 文本清洗
# ----------------------------------------------------------------------------

THINK_RE = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", re.S | re.I)
OPEN_THINK_RE = re.compile(r"<think(?:ing)?>.*$", re.S | re.I)
TAG_RE = re.compile(r"<\s*(emotion|action|expr|表情|动作)\s*[:：]\s*([^>]+?)\s*>", re.I)


def strip_think(text: str) -> str:
    if not CFG.get("enable_think_filter", True):
        return text
    text = THINK_RE.sub("", text)
    text = OPEN_THINK_RE.sub("", text)  # 未闭合的推理块，直接丢弃到结尾
    return text


def parse_tags(text: str) -> tuple[Optional[str], Optional[str], str]:
    """抽出 <emotion:xx> / <action:xx>，并清掉所有残留标签。"""
    emotion: Optional[str] = None
    action: Optional[str] = None

    if CFG.get("enable_emotion_parse", True):
        for match in list(TAG_RE.finditer(text)):
            kind = match.group(1).lower()
            value = match.group(2).strip().lower()
            if kind in ("emotion", "expr", "表情"):
                emotion = emotion or value
            elif kind in ("action", "动作"):
                action = action or value
        text = TAG_RE.sub("", text)

    # 清掉模型自作主张加的其它尖括号标记（保留正常的中文尖括号内容太少见，统一剔除）
    text = re.sub(r"</?[a-zA-Z_][a-zA-Z0-9_\-]*\s*:[^>]{0,40}>", "", text)
    text = re.sub(r"</?(think|emotion|action)\s*>", "", text, flags=re.I)
    return emotion, action, text


def strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)          # 代码块
    text = re.sub(r"`([^`]*)`", r"\1", text)                   # 行内代码
    text = re.sub(r"\*\*([^*]*)\*\*", r"\1", text)             # 粗体
    text = re.sub(r"__([^_]*)__", r"\1", text)                 # 粗体
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)          # 标题
    text = re.sub(r"(?m)^\s*[-*+]\s+", "· ", text)             # 列表
    text = re.sub(r"(?m)^\s*>\s?", "", text)                   # 引用
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)           # 图片
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)       # 链接
    text = re.sub(r"(?m)^\s*[-—*_=]{3,}\s*$", "", text)        # 分隔线
    return text


def normalize_ws(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def clip_reply(text: str) -> str:
    limit = int(CFG.get("max_reply_chars", 260))
    if len(text) <= limit:
        return text

    head = text[:limit]
    for sep in ("。", "！", "？", "…", "~", "!", "?", "."):
        pos = head.rfind(sep)
        if pos >= limit * 0.55:
            return head[: pos + 1]
    return head.rstrip() + "……"


def clean_reply(raw: str) -> tuple[Optional[str], Optional[str], str]:
    text = strip_think(raw)
    emotion, action, text = parse_tags(text)
    text = strip_markdown(text)
    text = normalize_ws(text)
    text = clip_reply(text)
    return emotion, action, text


# ----------------------------------------------------------------------------
# AstrBot 回复解析
# ----------------------------------------------------------------------------

PRIORITY_KEYS = ("delta", "text", "content", "answer", "reply", "message")
SKIP_KEYS = {
    "type", "event", "role", "kind", "status", "name", "id", "index",
    "finish_reason", "usage", "session_id", "conversation_id", "message_id",
    "created", "model", "object", "state", "done", "is_end",
}
NOISE = {
    "plain", "image", "record", "file", "video", "reply",
    "assistant", "user", "system", "start", "end", "done", "ok",
    "delta", "text", "content", "message", "type", "data", "event",
}


def find_text(obj: Any, depth: int = 0) -> str:
    """在一段 SSE 事件里找最像正文的字符串。"""
    if depth > 8 or obj is None:
        return ""
    if isinstance(obj, bool):
        return ""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, (int, float)):
        return ""
    if isinstance(obj, list):
        for item in obj:
            found = find_text(item, depth + 1)
            if found:
                return found
        return ""
    if isinstance(obj, dict):
        for key in PRIORITY_KEYS:
            if key in obj:
                found = find_text(obj[key], depth + 1)
                if found:
                    return found
        for key, value in obj.items():
            if key.lower() in SKIP_KEYS:
                continue
            found = find_text(value, depth + 1)
            if found:
                return found
    return ""


def merge_fragment(acc: str, frag: str) -> str:
    """兼容“增量片段”和“累计快照”两种流式格式。"""
    if not frag:
        return acc
    if not acc:
        return frag
    if frag.startswith(acc):        # 快照：新内容包含旧内容
        return frag
    if acc.endswith(frag):          # 重复推送
        return acc
    if frag in acc:
        return acc
    return acc + frag


# AstrBot 的正文事件：type=plain（逐 token）+ 最后一条 type=complete（整段）
# reasoning 类的是模型的思考过程，必须丢掉，否则会混进对话框
TEXT_EVENT_TYPES = {"plain", "text", "delta", "content", "answer", "reply", "message", "chunk", "token"}
REASONING_CHAIN_TYPES = {"reasoning", "think", "thinking", "analysis", "cot"}


def extract_event_text(payload: Any) -> str:
    """只从明确携带正文的事件里取字，其它事件一律当成噪声。"""
    if not isinstance(payload, dict):
        return ""

    etype = str(payload.get("type", "")).lower()

    if etype == "plain":
        chain = str(payload.get("chain_type") or "").lower()
        if chain in REASONING_CHAIN_TYPES:
            return ""
        data = payload.get("data")
        return data if isinstance(data, str) else ""

    if etype in TEXT_EVENT_TYPES:
        data = payload.get("data", payload)
        text = find_text(data)
        if text and text.strip().lower() in NOISE:
            return ""
        return text

    return ""


async def read_astrbot_reply(resp: httpx.Response) -> str:
    content_type = (resp.headers.get("content-type") or "").lower()
    acc = ""
    final = ""

    # 非流式：直接就是 JSON
    if "json" in content_type:
        try:
            payload = json.loads(await resp.aread())
        except Exception:
            return ""
        return extract_event_text(payload) or ""

    async for line in resp.aiter_lines():
        line = line.strip()
        if not line or line.startswith(":"):
            continue

        if line.startswith("event:") or line.startswith("id:") or line.startswith("retry:"):
            continue

        if line.startswith("data:"):
            data = line[5:].strip()
            if not data or data in ("[DONE]", "DONE"):
                continue
            try:
                payload = json.loads(data)
            except Exception:
                continue

            if isinstance(payload, dict) and str(payload.get("type", "")).lower() == "complete":
                # AstrBot 最后会发一条完整正文，直接用它对，比拼碎片可靠
                done = payload.get("data")
                if isinstance(done, str) and done.strip():
                    final = done

            frag = extract_event_text(payload)
            if frag:
                acc = merge_fragment(acc, frag)

    return final or acc


async def call_astrbot(message: str, astrbot_session_id: str) -> str:
    # 联调模式：不连 AstrBot，直接返回固定回复，用来验证 MAS → 桥接 这一段
    if CFG.get("mock_mode"):
        await asyncio.sleep(0.4)
        return (
            "<emotion:happy>\n"
            "我在呢，刚才你说的是「%s」对吧？这句话是我在测试模式下回的，"
            "说明游戏这边的链路已经通了。"
        ) % message[:60]

    base = str(CFG["astrbot_base_url"]).rstrip("/")
    url = f"{base}/api/v1/chat"

    api_key = str(CFG.get("astrbot_api_key", "")).strip()
    if not api_key or "请替换" in api_key:
        raise HTTPException(
            status_code=500,
            detail="config.json 里的 astrbot_api_key 还没填。AstrBot WebUI → 设置 → OpenAPI → 创建 API Key（至少勾选 chat）。",
        )

    payload = {
        "username": CFG.get("astrbot_username", "monika_player"),
        "session_id": astrbot_session_id,
        "message": message,
        "enable_streaming": bool(CFG.get("astrbot_enable_streaming", True)),
    }
    # 指定 AstrBot 的配置档案（config_id），让 MAS 这边走 Monika 人格而不是默认档案
    config_id = str(CFG.get("astrbot_config_id", "") or "").strip()
    if config_id:
        payload["config_id"] = config_id

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream, application/json",
    }

    timeout = httpx.Timeout(
        connect=10.0,
        read=float(CFG.get("astrbot_timeout", 120)),
        write=15.0,
        pool=10.0,
    )

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                if resp.status_code == 401:
                    raise HTTPException(status_code=502, detail="AstrBot 拒绝了这个 API Key（401），请重新创建或检查是否复制完整。")
                if resp.status_code == 403:
                    raise HTTPException(status_code=502, detail="API Key 权限不足（403）：创建 Key 时需要勾选 chat scope。")
                if resp.status_code == 404:
                    raise HTTPException(
                        status_code=502,
                        detail="AstrBot 返回 404：请确认版本 ≥ v4.18.0，且 astrbot_base_url 填的是 WebUI 端口（默认 6185）的根地址。",
                    )
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "ignore")[:500]
                    raise HTTPException(status_code=502, detail=f"AstrBot 返回 {resp.status_code}：{body}")

                return await read_astrbot_reply(resp)

    except HTTPException:
        raise
    except httpx.ConnectError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"连不上 AstrBot（{base}）。确认 AstrBot 正在运行、端口正确：{exc}",
        ) from exc
    except httpx.ReadTimeout as exc:
        raise HTTPException(status_code=504, detail="AstrBot 响应超时，模型或工具调用可能卡住了。") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"请求 AstrBot 失败：{exc}") from exc


# ----------------------------------------------------------------------------
# FastAPI
# ----------------------------------------------------------------------------

app = FastAPI(title="MAS x AstrBot Bridge", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "astrbot_base_url": CFG.get("astrbot_base_url"),
        "key_configured": "请替换" not in str(CFG.get("astrbot_api_key", "")),
        "sessions": len(STATE),
        "time": time.time(),
    }


@app.post("/api/mas/chat", response_model=ChatResponse)
async def mas_chat(req: ChatRequest):
    started = time.time()
    session_id, session = get_session(req.session_id)

    if req.clear_history:
        # AstrBot 侧的上下文靠 session_id 隔离：换一个 id 就等于清空上下文
        session["astrbot_session_id"] = f"mas-{session_id}-{uuid.uuid4().hex[:8]}"
        session["history"] = []

    user_text = req.user_text.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="user_text 为空")

    message = user_text
    if CFG.get("enable_state_prefix") and req.scene_state:
        message = f"[当前场景] {req.scene_state}\n[玩家] {req.player_name or 'Player'}：{user_text}"

    # AstrBot 的 /api/v1/chat 不保证跨请求带上下文，这里把本地最近几轮对话一起发过去
    mem_turns = int(CFG.get("history_limit", 0) or 0)
    past = session.get("history") or []
    if mem_turns > 0 and past:
        recent = past[-mem_turns * 2:]
        lines = []
        for item in recent:
            who = "玩家" if item.get("role") == "user" else "莫妮卡"
            lines.append(f"{who}：{str(item.get('content', '')).strip()}")
        message = (
            "（以下是你们之前聊过的内容，用来保持记忆，不要复述，也不要当成新消息）\n"
            + "\n".join(lines)
            + "\n（历史结束）\n\n"
            + message
        )

    raw = ""
    emotion, action, text = "", "", ""
    # AstrBot 偶尔会返回空回复（模型空输出 / 流断掉），空就重试，别让莫妮卡在游戏里装傻
    for attempt in range(3):
        raw = await call_astrbot(message, session["astrbot_session_id"])
        emotion, action, text = clean_reply(raw or "")
        if text:
            break
        await asyncio.sleep(0.6 * (attempt + 1))

    if not text:
        text = "……我刚才走神了，你能再说一次吗？"

    if CFG.get("keep_local_history", True):
        session["history"].append({"role": "user", "content": user_text, "time": started})
        session["history"].append(
            {
                "role": "assistant",
                "content": text,
                "emotion": emotion,
                "action": action,
                "time": time.time(),
            }
        )
        limit = int(CFG.get("history_limit", 0) or 0)
        if limit > 0:
            session["history"] = session["history"][-limit * 2:]

        session["updated_at"] = time.time()
        save_state(STATE)

    return ChatResponse(
        session_id=session_id,
        text=text,
        emotion=emotion,
        action=action,
        elapsed=round(time.time() - started, 2),
        raw=(raw or "")[:2000],
    )


@app.post("/api/mas/clear")
async def mas_clear(session_id: str):
    if session_id in STATE:
        STATE[session_id]["astrbot_session_id"] = f"mas-{session_id}-{uuid.uuid4().hex[:8]}"
        STATE[session_id]["history"] = []
        STATE[session_id]["updated_at"] = time.time()
        save_state(STATE)
    return {"ok": True, "session_id": session_id}


@app.get("/api/mas/session/{session_id}")
async def mas_session(session_id: str):
    session = STATE.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")
    return {
        "session_id": session_id,
        "astrbot_session_id": session.get("astrbot_session_id"),
        "history": session.get("history", []),
        "updated_at": session.get("updated_at"),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=CFG.get("host", "127.0.0.1"),
        port=int(CFG.get("port", 8765)),
        reload=False,
    )
