"""MERIDIAN read/write API.

Bound to loopback by the systemd unit and compose file. This is an operator
console backend, not a public service. If `MERIDIAN_INTERNAL_TOKEN` is set,
mutating routes require `Authorization: Bearer <token>`; reads stay open on
loopback so the local UI works without a login dance.

Every response goes through `to_jsonable` so dates, UUIDs and numerics are
serialised consistently for the Next.js console and the CLI.
"""

from __future__ import annotations

import hmac
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from ..core.models import ObservationEnvelope, parse_observation_file
from ..core.normalizers import NormalizationError
from ..fabric import indexer, queries, registry
from ..fabric.db import connect, load_env_file
from ..fabric.search import SearchRouter
from ..fabric.writer import ensure_workspace, ingest_envelopes, ingest_observation


def _workspace_id(conn) -> str:
    return ensure_workspace(conn)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_env_file()
    app.state.workspace_id = None
    app.state.startup_error = None
    try:
        with connect() as conn:
            app.state.workspace_id = ensure_workspace(conn)
            conn.commit()
    except Exception as exc:  # keep the process up; healthz reports it
        app.state.startup_error = f"{type(exc).__name__}: {exc}"
    yield


app = FastAPI(
    title="MERIDIAN API",
    version="0.1.0",
    description="Local-first investigative fabric. Loopback only.",
    lifespan=lifespan,
)


def get_conn():
    with connect() as conn:
        yield conn


def require_internal(authorization: str | None = Header(default=None)) -> None:
    expected = os.environ.get("MERIDIAN_INTERNAL_TOKEN", "")
    if not expected:
        return
    supplied = ""
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="invalid internal token")


class CaseCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    legal_basis: str = Field(min_length=1)
    auth_reference: str = Field(min_length=1)
    client_ref: str | None = None
    jurisdiction: str | None = None
    classification: str = "confidential"
    scope_note: str | None = None


@app.get("/healthz")
def healthz(conn=Depends(get_conn)) -> dict[str, Any]:
    db_ok = True
    error = None
    counts: dict[str, int] = {}
    workspace_id = None
    try:
        workspace_id = _workspace_id(conn)
        counts = queries.counts(conn, workspace_id)
        conn.commit()
    except Exception as exc:
        db_ok = False
        error = f"{type(exc).__name__}: {exc}"

    return queries.to_jsonable(
        {
            "status": "ok" if db_ok else "degraded",
            "db": db_ok,
            "workspace_id": workspace_id,
            "counts": counts,
            "search": SearchRouter().status(),
            "startup_error": error or app.state.startup_error,
        }
    )


# -- cases ------------------------------------------------------------------

@app.get("/v1/cases")
def cases(conn=Depends(get_conn), limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    workspace_id = _workspace_id(conn)
    items = queries.list_cases(conn, workspace_id, limit=limit)
    conn.commit()
    return queries.to_jsonable({"items": items, "count": len(items)})


@app.post("/v1/cases", dependencies=[Depends(require_internal)])
def create_case(body: CaseCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    workspace_id = _workspace_id(conn)
    try:
        case = queries.create_case(
            conn,
            workspace_id,
            code=body.code,
            title=body.title,
            legal_basis=body.legal_basis,
            auth_reference=body.auth_reference,
            client_ref=body.client_ref,
            jurisdiction=body.jurisdiction,
            classification=body.classification,
            scope_note=body.scope_note,
        )
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable(case)


@app.get("/v1/cases/{ref}")
def get_case(ref: str, conn=Depends(get_conn)) -> dict[str, Any]:
    workspace_id = _workspace_id(conn)
    case = queries.get_case(conn, workspace_id, ref)
    conn.commit()
    if case is None:
        raise HTTPException(status_code=404, detail="case not found")
    return queries.to_jsonable(case)


@app.get("/v1/cases/{ref}/observations")
def case_observations(ref: str, conn=Depends(get_conn),
                      limit: int = Query(200, ge=1, le=2000)) -> dict[str, Any]:
    workspace_id = _workspace_id(conn)
    case = queries.get_case(conn, workspace_id, ref)
    if case is None:
        conn.commit()
        raise HTTPException(status_code=404, detail="case not found")
    rows = queries.case_observations(conn, str(case["id"]), limit=limit)
    conn.commit()
    return queries.to_jsonable({"case_id": case["id"], "items": rows, "count": len(rows)})


# -- entities ---------------------------------------------------------------

@app.get("/v1/entities/{kind}/{value:path}/observations")
def entity_observations(kind: str, value: str, conn=Depends(get_conn),
                        limit: int = Query(100, ge=1, le=1000)) -> dict[str, Any]:
    try:
        found = queries.get_entity(conn, kind, value)
    except (NormalizationError, ValueError) as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if found is None:
        conn.commit()
        raise HTTPException(status_code=404, detail="entity not found")
    rows = queries.entity_observations(conn, str(found["id"]), limit=limit)
    conn.commit()
    return queries.to_jsonable(
        {"entity_id": found["id"], "items": rows, "count": len(rows)}
    )


@app.get("/v1/entities/{kind}/{value:path}/neighbors")
def entity_neighbors(kind: str, value: str, conn=Depends(get_conn),
                     limit: int = Query(100, ge=1, le=1000)) -> dict[str, Any]:
    try:
        found = queries.get_entity(conn, kind, value)
    except (NormalizationError, ValueError) as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if found is None:
        conn.commit()
        raise HTTPException(status_code=404, detail="entity not found")
    rows = queries.entity_neighbors(conn, str(found["id"]), limit=limit)
    conn.commit()
    return queries.to_jsonable(
        {"entity_id": found["id"], "items": rows, "count": len(rows)}
    )


# NOTE: the single-entity catch-all is registered LAST. Its `{value:path}`
# converter matches slashes, so it would otherwise swallow the `/observations`
# and `/neighbors` suffixes above and those routes would never match.
@app.get("/v1/entities/{kind}/{value:path}")
def entity(kind: str, value: str, conn=Depends(get_conn)) -> dict[str, Any]:
    try:
        found = queries.get_entity(conn, kind, value)
    except (NormalizationError, ValueError) as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    conn.commit()
    if found is None:
        raise HTTPException(status_code=404, detail="entity not found")
    return queries.to_jsonable(found)


# -- observations -----------------------------------------------------------

@app.get("/v1/observations/{observation_id}")
def observation(observation_id: str, conn=Depends(get_conn)) -> dict[str, Any]:
    row = queries.get_observation(conn, observation_id)
    conn.commit()
    if row is None:
        raise HTTPException(status_code=404, detail="observation not found")
    return queries.to_jsonable(row)


@app.post("/v1/observations", dependencies=[Depends(require_internal)])
def ingest(body: Any = Body(...), conn=Depends(get_conn)) -> dict[str, Any]:
    """Accept one envelope, a list, `{observations:[...]}` or a JSON string."""
    try:
        if isinstance(body, str):
            envelopes = parse_observation_file(body)
        elif isinstance(body, list):
            envelopes = [ObservationEnvelope.from_dict(item) for item in body]
        elif isinstance(body, dict) and "observations" in body:
            envelopes = [ObservationEnvelope.from_dict(item) for item in body["observations"]]
        else:
            envelopes = [ObservationEnvelope.from_dict(body)]
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    workspace_id = _workspace_id(conn)
    try:
        results = ingest_envelopes(conn, envelopes, workspace_id, actor_label="api")
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    conn.commit()

    # Mirror to Meilisearch when present; never fail the ingest over it.
    for result in results:
        if not result.deduplicated:
            try:
                indexer.index_observation(conn, result.observation_id)
            except Exception:
                conn.rollback()
                break

    return queries.to_jsonable(
        {
            "items": [r.to_dict() for r in results],
            "count": len(results),
            "deduplicated": sum(1 for r in results if r.deduplicated),
        }
    )


# -- search & tools ---------------------------------------------------------

@app.get("/v1/search")
def search(
    q: str = Query(..., min_length=1),
    conn=Depends(get_conn),
    limit: int = Query(50, ge=1, le=500),
    meili: bool = Query(True),
) -> dict[str, Any]:
    result = SearchRouter(prefer_meili=meili).search(conn, q, limit=limit)
    conn.commit()
    return queries.to_jsonable(result)


@app.get("/v1/tools")
def tools(conn=Depends(get_conn)) -> dict[str, Any]:
    workspace_id = _workspace_id(conn)
    rows = conn.execute(
        """
        SELECT name, kind, version, taint_max, enabled, health, manifest
        FROM tool WHERE workspace_id = %s ORDER BY name
        """,
        (workspace_id,),
    ).fetchall()
    conn.commit()
    return queries.to_jsonable({"items": [dict(r) for r in rows], "count": len(rows)})


@app.post("/v1/tools/sync", dependencies=[Depends(require_internal)])
def sync_tools(conn=Depends(get_conn)) -> dict[str, Any]:
    workspace_id = _workspace_id(conn)
    try:
        counts = registry.sync_tools(conn, workspace_id)
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable({"synced": counts})
