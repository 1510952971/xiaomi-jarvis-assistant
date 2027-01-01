import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class DeviceHub:
    """Manages live WebSocket connections from the Xiaomi Android companion."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast_action(self, action: dict[str, Any]) -> int:
        if not self._connections:
            return 0
        message = {"type": "device_action", "action": action}
        delivered = 0
        stale: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(message)
                delivered += 1
            except Exception as exc:
                logger.debug("Removing stale device websocket: %s", exc)
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)
        return delivered
