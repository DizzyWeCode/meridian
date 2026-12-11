"""Entity resolution (ER) candidate queue and reversible merge/split routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ...fabric import graph, queries
from ..app import _actor_for, _resolve_workspace, get_conn, require_user, require_write

router = APIRouter(tags=["entities"])


class EntityMergeRequest(BaseModel):
    from_id: str = Field(min_length=1)
    into_id: str = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=500)
    approval_id: str | None = None
    human_confirmed: bool = False


class EntitySplitRequest(BaseModel):
    merge_id: str = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=500)


@router.get("/v1/er/candidates")
def list_er_candidates(
    limit: int = Query(default=50, ge=1, le=200),
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    items = graph.list_er_candidates(conn, workspace_id, limit=limit)
    conn.commit()
    return queries.to_jsonable({"items": items, "count": len(items)})


@router.post("/v1/entities/merge")
def merge_entities(
    body: EntityMergeRequest,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_write),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    actor_id, actor_label = _actor_for(user)
    try:
        result = graph.merge_entities(
            conn,
            workspace_id,
            from_id=body.from_id,
            into_id=body.into_id,
            reason=body.reason,
            actor_id=actor_id,
            actor_label=actor_label,
            approval_id=body.approval_id,
            human_confirmed=body.human_confirmed,
        )
    except PermissionError as exc:
        conn.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable(result)


@router.post("/v1/entities/split")
def split_entity(
    body: EntitySplitRequest,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_write),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    actor_id, actor_label = _actor_for(user)
    try:
        result = graph.split_entity(
            conn,
            workspace_id,
            merge_id=body.merge_id,
            reason=body.reason,
            actor_id=actor_id,
            actor_label=actor_label,
        )
    except ValueError as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable(result)
