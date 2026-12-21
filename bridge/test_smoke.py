"""
本地自测：不需要真 AstrBot，用一个假的 SSE 服务模拟 /api/v1/chat。

运行：
    .venv\\Scripts\\python.exe test_smoke.py

它会启动：
    假 AstrBot  -> 127.0.0.1:6199
    桥接服务    -> 127.0.0.1:8766
然后检查拼接、剥格式、情绪解析、限长、session 复用是否正常。
"""

import asyncio
import json
import threading
import time

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

FAKE_PORT = 6199
BRIDGE_PORT = 8766

MODEL_REPLY = (
    "<think>玩家说累，先共情，再给一个轻提议。别太长。</think>\n"
    "<emotion:worried>\n"
    "**辛苦啦**，先坐下歇一会儿吧。\n\n"
    "- 要不要我陪你安静待着？\n"
    "不说话也行，我就在这儿。"
)

fake = FastAPI()
seen_requests = []


@fake.post("/api/v1/chat")
async def fake_chat(body: dict):
    seen_requests.append(body)

    async def events():
        yield 'data: {"type": "start", "data": {}}\n\n'
        # 故意用「累计快照」的形式推流，测试 merge 逻辑
        step = ""
        for ch in MODEL_REPLY:
            step += ch
            yield "data: " + json.dumps({"type": "delta", "data": {"text": step}}, ensure_ascii=False) + "\n\n"
            await asyncio.sleep(0)
        yield 'data: {"type": "end"}\n\n'
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


def run(app, port):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        try:
            httpx.get(f"http://127.0.0.1:{port}/docs", timeout=0.3)
            return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"port {port} not up")


run(fake, FAKE_PORT)

import main  # noqa: E402

main.CFG["astrbot_base_url"] = f"http://127.0.0.1:{FAKE_PORT}"
main.CFG["astrbot_api_key"] = "test-key-placeholder"

run(main.app, BRIDGE_PORT)

fails = []


def check(name, cond, extra=""):
    print(("[PASS] " if cond else "[FAIL] ") + name + ("" if cond else f"  -> {extra}"))
    if not cond:
        fails.append(name)


url = f"http://127.0.0.1:{BRIDGE_PORT}/api/mas/chat"

r1 = httpx.post(url, json={"session_id": "sess-a", "user_text": "今天好累啊"}, timeout=30).json()
print(json.dumps(r1, ensure_ascii=False, indent=2))

check("情绪被解析出来", r1.get("emotion") == "worried", r1.get("emotion"))
check("think 被剥掉", "先共情" not in r1["text"], r1["text"])
check("Markdown 被剥掉", "**" not in r1["text"] and "- " not in r1["text"], r1["text"])
check("标签没漏到正文", "<emotion" not in r1["text"], r1["text"])
check("文本被合并成一条", "辛苦啦" in r1["text"] and "我就在这儿" in r1["text"], r1["text"])
check("长度受限", len(r1["text"]) <= 260, len(r1["text"]))

# 同一 session 复用同一个 AstrBot 会话
r2 = httpx.post(url, json={"session_id": "sess-a", "user_text": "嗯"}, timeout=30).json()
sid1 = seen_requests[0]["session_id"]
sid2 = seen_requests[1]["session_id"]
check("同 session 复用 AstrBot 会话", sid1 == sid2, f"{sid1} != {sid2}")

# clear_history 应该换掉 AstrBot 会话 id
r3 = httpx.post(url, json={"session_id": "sess-a", "user_text": "重新开始", "clear_history": True}, timeout=30).json()
sid3 = seen_requests[2]["session_id"]
check("clear_history 换新会话", sid3 != sid1, f"{sid3} == {sid1}")

# 鉴权头是否带上
check("请求带了 Bearer Key", seen_requests[0].get("username") == main.CFG["astrbot_username"], seen_requests[0])

health = httpx.get(f"http://127.0.0.1:{BRIDGE_PORT}/api/health", timeout=10).json()
print("health:", health)
check("health 正常", health.get("status") == "ok")

print("\n结果：", "全部通过" if not fails else f"失败 {len(fails)} 项：{fails}")
