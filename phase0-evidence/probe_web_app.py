"""Phase 0 probe: FastAPI app + uvicorn + JSON API + Server-Sent Events streaming."""
import asyncio, json
from fastapi import FastAPI
from fastapi.responses import StreamingResponse, HTMLResponse

app = FastAPI(title="phase0-probe")

@app.get("/api/health")
async def health():
    return {"status": "ok", "python": "3.12", "framework": "fastapi"}

@app.get("/api/stream")
async def stream():
    async def gen():
        for i in range(5):
            yield f"event: progress\ndata: {json.dumps({'step': i+1, 'of': 5})}\n\n"
            await asyncio.sleep(0.15)
        yield "event: done\ndata: {\"ok\": true}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")

@app.get("/", response_class=HTMLResponse)
async def index():
    return "<h1>probe</h1>"
