"""Graph exploration, pathfinding, centrality, and saved views routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ...fabric import graph, queries
from ..app import _actor_for, _resolve_workspace, get_conn, require_user, require_write

router = APIRouter(prefix="/v1/graph", tags=["graph"])


class SavedViewCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    surface: str = Field(default="graph", min_length=1, max_length=64)
    config: dict[str, Any] = Field(default_factory=dict)


@router.get("/subgraph")
def get_subgraph(
    case_id: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    predicate: str | None = Query(default=None),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
    as_of: datetime | None = Query(default=None),
    hide_isolates: bool = Query(default=False),
    limit: int = Query(default=2000, ge=1, le=2000),
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    data = graph.get_subgraph(
        conn,
        workspace_id,
        case_id=case_id,
        entity_type=entity_type,
        predicate=predicate,
        min_confidence=min_confidence,
        as_of=as_of,
        hide_isolates=hide_isolates,
        limit=limit,
    )
    conn.commit()
    return queries.to_jsonable(data)


@router.get("/neighbors/{entity_id}")
def get_neighbors(
    entity_id: str,
    as_of: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    data = graph.get_neighbors(
        conn,
        workspace_id,
        entity_id,
        as_of=as_of,
        limit=limit,
    )
    conn.commit()
    if data is None:
        raise HTTPException(status_code=404, detail="entity not found")
    return queries.to_jsonable(data)


@router.get("/path")
def get_shortest_path(
    src: str | None = Query(default=None),
    dst: str | None = Query(default=None),
    src_id: str | None = Query(default=None),
    dst_id: str | None = Query(default=None),
    as_of: datetime | None = Query(default=None),
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    resolved_src = src or src_id
    resolved_dst = dst or dst_id
    if not resolved_src or not resolved_dst:
        raise HTTPException(status_code=422, detail="src and dst query parameters are required")
    workspace_id = _resolve_workspace(conn, user)
    data = graph.shortest_path(
        conn,
        workspace_id,
        resolved_src,
        resolved_dst,
        as_of=as_of,
    )
    conn.commit()
    return queries.to_jsonable(data)


@router.get("/centrality")
def get_centrality(
    case_id: str | None = Query(default=None),
    as_of: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=2000),
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    data = graph.compute_centrality(
        conn,
        workspace_id,
        case_id=case_id,
        as_of=as_of,
        limit=limit,
    )
    conn.commit()
    return queries.to_jsonable(data)


@router.get("/views")
def list_views(
    surface: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    rows = graph.list_saved_views(conn, workspace_id, surface=surface, limit=limit)
    conn.commit()
    return queries.to_jsonable({"items": rows, "count": len(rows)})


@router.post("/views", status_code=201)
def create_view(
    body: SavedViewCreate,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_write),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    actor_id, actor_label = _actor_for(user)
    try:
        view = graph.create_saved_view(
            conn,
            workspace_id,
            name=body.name,
            surface=body.surface,
            config=body.config,
            actor_id=actor_id,
            actor_label=actor_label,
        )
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable({"view": view})
