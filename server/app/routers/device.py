from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect

from ..auth import authorize_device, require_auth
from ..models import ActionAck, ActionStatus, SocketAck

router = APIRouter(tags=["device"])


@router.get("/api/v1/device/actions", dependencies=[Depends(require_auth)])
def list_device_actions(request: Request, status: ActionStatus | None = None) -> dict:
    return {"actions": request.app.state.store.list_device_actions(status=status)}


@router.post("/api/v1/device/actions/{action_id}/ack", dependencies=[Depends(require_auth)])
def ack_device_action(action_id: str, body: ActionAck, request: Request) -> dict:
    updated = request.app.state.store.update_device_action(action_id, body.status, body.result)
    if not updated:
        raise HTTPException(404, "Device action not found")
    return updated


@router.websocket("/ws/device")
async def device_websocket(websocket: WebSocket) -> None:
    if not authorize_device(websocket):
        await websocket.close(code=1008)
        return

    hub = websocket.app.state.hub
    store = websocket.app.state.store
    await hub.connect(websocket)

    try:
        # Flush any pending actions on initial connect
        for action in store.list_device_actions(status="pending"):
            await websocket.send_json({"type": "device_action", "action": action})

        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
            elif msg_type == "ack":
                ack = SocketAck.model_validate(msg)
                store.update_device_action(ack.action_id, ack.status, ack.result)
    except WebSocketDisconnect:
        hub.disconnect(websocket)
    except Exception:
        hub.disconnect(websocket)
