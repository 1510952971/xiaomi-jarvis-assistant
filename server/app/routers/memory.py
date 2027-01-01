from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth import require_auth
from ..models import MemoryInput, RuleUpdate

router = APIRouter(prefix="/api/v1", tags=["memory-and-rules"], dependencies=[Depends(require_auth)])


@router.get("/memory")
def list_memories(request: Request) -> dict:
    return {"memories": request.app.state.store.list_memories()}


@router.put("/memory/{key}")
def upsert_memory(key: str, body: MemoryInput, request: Request) -> dict:
    return request.app.state.store.upsert_memory(key, body.value, body.category)


@router.delete("/memory/{key}")
def delete_memory(key: str, request: Request) -> dict:
    deleted = request.app.state.store.delete_memory(key)
    if not deleted:
        raise HTTPException(404, "Memory key not found")
    return {"deleted": True, "key": key}


@router.get("/rules")
def list_rules(request: Request) -> dict:
    return {"rules": request.app.state.store.list_rules()}


@router.put("/rules/{rule_id}")
def update_rule(rule_id: str, body: RuleUpdate, request: Request) -> dict:
    updated = request.app.state.store.update_rule(
        rule_id,
        name=body.name,
        autonomy_level=body.autonomy_level,
        enabled=body.enabled,
        description=body.description,
    )
    if not updated:
        raise HTTPException(404, "Rule not found")
    return updated
