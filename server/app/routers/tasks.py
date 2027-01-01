from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth import require_auth
from ..models import ChooseInput, ReplanInput, TaskStatus
from ..planner import TaskStateConflict, choose_task_option, replan_task

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"], dependencies=[Depends(require_auth)])


@router.get("")
def list_tasks(request: Request, status: TaskStatus | None = None) -> dict:
    store = request.app.state.store
    return {"tasks": store.list_tasks(status=status)}


@router.get("/{task_id}")
def get_task(task_id: str, request: Request) -> dict:
    store = request.app.state.store
    task = store.get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    jobs = store.list_scheduled_jobs(task_id=task_id)
    return {**task, "scheduled_jobs": jobs}


@router.post("/{task_id}/choose")
async def choose_option(task_id: str, body: ChooseInput, request: Request) -> dict:
    try:
        result = await choose_task_option(
            task_id=task_id,
            option_id=body.option_id,
            store=request.app.state.store,
            hub=request.app.state.hub,
        )
    except TaskStateConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Task not found")
    return result


@router.post("/{task_id}/replan")
async def replan(task_id: str, body: ReplanInput, request: Request) -> dict:
    try:
        result = await replan_task(task_id, body, request.app.state.store, request.app.state.hub)
    except OverflowError as exc:
        raise HTTPException(422, "Timing change exceeds the supported date range") from exc
    except TaskStateConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Task not found")
    return result


@router.post("/{task_id}/cancel")
async def cancel_task(task_id: str, request: Request) -> dict:
    store = request.app.state.store
    task = store.update_task_status(task_id, "cancelled")
    if not task:
        raise HTTPException(404, "Task not found")
    store.cancel_task_jobs(task_id)
    return task
