import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.agents.graph import run_turn
from app.config import APP_NAME, settings
from app.models.schemas import ChatRequest


app = FastAPI(title=APP_NAME, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/chat")
async def chat(req: ChatRequest):
    try:
        result = run_turn(req.message)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"处理请求失败: {exc}") from exc

    return {
        "reply": result.get("final_response", ""),
        "intent": result.get("intent", "general"),
        "thought_chain": result.get("thought_chain", []),
        "escalation_ticket": result.get("escalation_ticket"),
    }


def _sse_frame(event: str, data: dict) -> str:
    return f"data: {json.dumps({'event': event, 'data': data})}\n\n"


async def _turn_events(message: str) -> AsyncIterator[str]:
    yield _sse_frame("thought", {
        "agent": "router",
        "status": "running",
        "detail": "正在分析您的意图...",
    })
    await asyncio.sleep(0.3)
    result = await asyncio.to_thread(run_turn, message)

    for thought in result.get("thought_chain", []):
        yield _sse_frame("thought", thought)
        await asyncio.sleep(0.2)

    yield _sse_frame("message", {"content": result.get("final_response", "")})
    if ticket := result.get("escalation_ticket"):
        yield _sse_frame("ticket", ticket)
    yield _sse_frame("done", {})


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest):
    return StreamingResponse(
        _turn_events(req.message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)
