import asyncio
from datetime import datetime, timezone
import json
import threading
from typing import Any
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pymongo.database import Database
from app.api.deps import authenticate_token_user
from app.database.mongodb import get_database

router = APIRouter(prefix="/events", tags=["Real-Time Synchronization"])

_subscribers_lock = threading.Lock()
_subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = []


def publish_workflow_event(
    event_type: str,
    claim_id: str,
    *,
    claim_status: str | None = None,
    assigned_delivery_agent_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Publish a lightweight status synchronization event to connected SSE listeners."""
    payload: dict[str, Any] = {
        "event_type": event_type,
        "claim_id": claim_id,
        "status": claim_status,
        "assigned_delivery_agent_id": assigned_delivery_agent_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **(extra or {}),
    }
    with _subscribers_lock:
        targets = list(_subscribers)

    for loop, queue in targets:
        try:
            if not loop.is_closed():
                loop.call_soon_threadsafe(_safe_put_nowait, queue, payload)
        except Exception:
            pass


def _safe_put_nowait(queue: asyncio.Queue[dict[str, Any]], payload: dict[str, Any]) -> None:
    if queue.full():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        queue.put_nowait(payload)
    except asyncio.QueueFull:
        pass


@router.get("/stream")
async def stream_workflow_events(
    request: Request,
    token: str = Query(...),
    once: bool = Query(default=False),
    db: Database = Depends(get_database),
):
    user = authenticate_token_user(token, db)
    user_role = user.get("role")
    user_code = user.get("user_code")

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
    sub = (loop, queue)
    with _subscribers_lock:
        _subscribers.append(sub)

    async def event_generator():
        try:
            init_payload = json.dumps({
                "event_type": "connected",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            yield f"event: connected\ndata: {init_payload}\n\n"
            if once:
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield f"event: ping\ndata: {json.dumps({'timestamp': datetime.now(timezone.utc).isoformat()})}\n\n"
                    continue

                if user_role == "Delivery Agent":
                    if item.get("assigned_delivery_agent_id") != user_code:
                        continue
                    # Never emit internal fraud scores or analyst fields to Delivery Agents
                    safe_item = {
                        "event_type": item.get("event_type"),
                        "claim_id": item.get("claim_id"),
                        "status": item.get("status"),
                        "assigned_delivery_agent_id": item.get("assigned_delivery_agent_id"),
                        "timestamp": item.get("timestamp"),
                    }
                    yield f"event: workflow_update\ndata: {json.dumps(safe_item)}\n\n"
                else:
                    yield f"event: workflow_update\ndata: {json.dumps(item)}\n\n"
        finally:
            with _subscribers_lock:
                if sub in _subscribers:
                    _subscribers.remove(sub)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
