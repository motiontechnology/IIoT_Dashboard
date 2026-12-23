import logging

from fastapi import WebSocket, WebSocketDisconnect

logger: logging.Logger = logging.getLogger(__name__)


class WebSocketManager:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}

    async def connect(self, asset_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.setdefault(asset_id, set()).add(websocket)

    def disconnect(self, asset_id: str, websocket: WebSocket) -> None:
        connections = self._connections.get(asset_id)
        if connections is None:
            return

        connections.discard(websocket)
        if not connections:
            del self._connections[asset_id]

    async def broadcast(self, asset_id: str, payload: dict[str, object]) -> None:
        for websocket in tuple(self._connections.get(asset_id, set())):
            try:
                await websocket.send_json(payload)
            except (OSError, RuntimeError, WebSocketDisconnect) as error:
                logger.warning(
                    "Removing unavailable WebSocket for asset %s: %s",
                    asset_id,
                    error,
                )
                self.disconnect(asset_id, websocket)
