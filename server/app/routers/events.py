from fastapi import APIRouter, Depends, Request

from ..auth import require_auth
from ..models import EventInput
from ..planner import ingest_event

router = APIRouter(prefix="/api/v1/events", tags=["events"], dependencies=[Depends(require_auth)])


@router.post("")
async def post_event(event: EventInput, request: Request) -> dict:
    return await ingest_event(
        event=event,
        store=request.app.state.store,
        llm=request.app.state.llm,
        hub=request.app.state.hub,
    )
