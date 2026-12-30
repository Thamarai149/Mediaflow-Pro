"""WebSocket connection manager for real-time download job progress updates."""

import asyncio
from collections import defaultdict
from typing import Any, Optional

from fastapi import WebSocket


class JobWebSocketManager:
    """Manages WebSocket subscribers per job_id with thread-safe broadcast support."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, job_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[job_id].add(websocket)

    def disconnect(self, job_id: str, websocket: WebSocket) -> None:
        if job_id in self._connections:
            self._connections[job_id].discard(websocket)
            if not self._connections[job_id]:
                del self._connections[job_id]

    async def broadcast(self, job_id: str, payload: dict[str, Any]) -> None:
        subscribers = list(self._connections.get(job_id, set()))
        stale: list[WebSocket] = []
        for ws in subscribers:
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(job_id, ws)

    def broadcast_from_thread(self, job_id: str, payload: dict[str, Any]) -> None:
        """Schedule a JSON broadcast safely from a background worker thread."""
        if self._loop is None or self._loop.is_closed():
            return
        if not self._connections.get(job_id):
            return
        asyncio.run_coroutine_threadsafe(self.broadcast(job_id, payload), self._loop)


ws_manager = JobWebSocketManager()
