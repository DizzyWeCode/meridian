"""MERIDIAN read/write API.

Bound to loopback by the systemd unit and compose file. This is an operator
console backend, not a public service.

Authentication & authorisation:
- When ``MERIDIAN_REQUIRE_AUTH=1``, every route except ``/healthz`` and
  ``/v1/auth/login``/``/v1/auth/logout`` requires a valid HMAC-signed
  ``meridian_session`` cookie; ``MERIDIAN_REQUIRE_AUTH`` unset preserves
  dev-open behaviour (with optional ``MERIDIAN_INTERNAL_TOKEN`` for writes).
- Roles: ``owner`` and ``analyst`` may write; ``reviewer`` and ``readonly``
  are rejected with HTTP 403 on mutating routes.
- Every query is scoped to the session user's ``workspace_id``.

Every response goes through ``to_jsonable`` so dates, UUIDs and numerics are
serialised consistently for the Next.js console and the CLI.
"""

from __future__ import annotations

import hmac
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Body, Cookie, Depends, FastAPI, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from . import auth
from ..core.models import ObservationEnvelope, parse_observation_file
from ..core.normalizers import NormalizationError
from ..core.vocab import Taint
from ..fabric import indexer, queries, registry
from ..fabric.db import connect, load_env_file
from ..fabric.search import SearchRouter
from ..fabric.writer import ensure_workspace, ingest_envelopes


def _workspace_id(conn) -> str:
    return ensure_workspace(conn)


def _auth_required() -> bool:
    return os.environ.get("MERIDIAN_REQUIRE_AUTH", "") == "1"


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


def get_optional_user(
    conn=Depends(get_conn),
    meridian_session: str | None = Cookie(default=None, alias=auth.COOKIE_NAME),
) -> dict[str, Any] | None:
    if not meridian_session:
        return None
    verified = auth.verify_session(meridian_session)
    if verified is None:
        return None
    user_id, _ = verified
    user = queries.get_user_by_id(conn, user_id)
    if user is None or not user.get("is_active"):
        return None
    return user


def require_user(
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any] | None:
    if _auth_required() and user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return user


def require_write(
    user: dict[str, Any] | None = Depends(require_user),
    authorization: str | None = Header(default=None),
) -> dict[str, Any] | None:
    if _auth_required():
        assert user is not None
        if user["role"] not in auth.WRITE_ROLES:
            raise HTTPException(
                status_code=403,
                detail="write access requires owner or analyst role",
            )
    else:
        require_internal(authorization)
    return user


def _resolve_workspace(conn, user: dict[str, Any] | None) -> str:
    if user is not None:
        return str(user["workspace_id"])
    return _workspace_id(conn)


def _actor_for(user: dict[str, Any] | None) -> tuple[str | None, str]:
    if user is not None:
        label = user.get("email") or user.get("display_name") or str(user["id"])
        return str(user["id"]), str(label)
    return None, "api"


# -- request models ---------------------------------------------------------

class LoginRequest(BaseModel):
    email: str | None = None
    username: str | None = None
    password: str = Field(min_length=1)
    workspace_id: str | None = None

    @model_validator(mode="after")
    def _require_identifier(self) -> "LoginRequest":
        if not ((self.email and self.email.strip()) or (self.username and self.username.strip())):
            raise ValueError("email or username is required")
        return self


class CaseCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    legal_basis: str = Field(min_length=1)
    auth_reference: str = Field(min_length=1)
    client_ref: str | None = None
    jurisdiction: str | None = None
    classification: str = "confidential"
    scope_note: str | None = None


class EvidenceCreate(BaseModel):
    sha256: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    size_bytes: int = Field(ge=0)
    taint: Taint
    case_id: str | None = None
    storage_path: str | None = None
    mime: str | None = None
    original_name: str | None = None
    origin_uri: str | None = None
    note: str | None = None

    @field_validator("sha256")
    @classmethod
    def _normalize_sha256(cls, value: str) -> str:
        return value.lower()


# -- health & auth ----------------------------------------------------------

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


@app.post("/v1/auth/login")
def login(body: LoginRequest, response: Response, conn=Depends(get_conn)) -> dict[str, Any]:
    identifier = (body.email or body.username or "").strip()
    user = queries.get_user_for_login(conn, identifier, workspace_id=body.workspace_id)
    if (
        user is None
        or not user.get("is_active")
        or not user.get("password_hash")
        or not auth.verify_password(body.password, user["password_hash"])
    ):
        conn.commit()
        raise HTTPException(status_code=401, detail="invalid credentials")

    expires_at = datetime.now(timezone.utc) + timedelta(seconds=auth.COOKIE_MAX_AGE)
    token = auth.sign_session(str(user["id"]), expires_at)

    public_user = {k: v for k, v in user.items() if k != "password_hash"}
    actor_id, actor_label = _actor_for(public_user)
    queries.write_audit(
        conn,
        str(user["workspace_id"]),
        actor_id=actor_id,
        actor_label=actor_label,
        action="auth.login",
        resource_type="app_user",
        resource_id=str(user["id"]),
    )
    conn.commit()

    response.set_cookie(
        key=auth.COOKIE_NAME,
        value=token,
        max_age=auth.COOKIE_MAX_AGE,
        httponly=True,
        samesite=auth.COOKIE_SAMESITE,
        path=auth.COOKIE_PATH,
    )
    return queries.to_jsonable({"user": public_user})


@app.post("/v1/auth/logout")
def logout(
    response: Response,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    if user is not None:
        actor_id, actor_label = _actor_for(user)
        queries.write_audit(
            conn,
            str(user["workspace_id"]),
            actor_id=actor_id,
            actor_label=actor_label,
            action="auth.logout",
            resource_type="app_user",
            resource_id=str(user["id"]),
        )
        conn.commit()
    response.delete_cookie(
        key=auth.COOKIE_NAME,
        path=auth.COOKIE_PATH,
        httponly=True,
        samesite=auth.COOKIE_SAMESITE,
    )
    return {"ok": True}


@app.get("/v1/auth/me")
def me(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    if user is not None:
        conn.commit()
        return queries.to_jsonable(
            {
                "authenticated": True,
                "auth_required": _auth_required(),
                "user": user,
            }
        )
    workspace_id = _workspace_id(conn)
    conn.commit()
    return queries.to_jsonable(
        {
            "authenticated": False,
            "auth_required": False,
            "user": None,
            "workspace_id": workspace_id,
        }
    )


# -- console read models (stats, audit, evidence, approvals) ----------------

@app.get("/v1/stats")
def stats(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    data = queries.stats(conn, workspace_id)
    conn.commit()
    return queries.to_jsonable(data)


@app.get("/v1/audit")
def audit(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    action: str | None = Query(None),
    actor: str | None = Query(None),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    items = queries.list_audit(
        conn,
        workspace_id,
        limit=limit,
        offset=offset,
        action=action,
        actor=actor,
    )
    total = queries.count_audit(conn, workspace_id, action=action, actor=actor)
    conn.commit()
    return queries.to_jsonable(
        {
            "items": items,
            "count": len(items),
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


@app.get("/v1/evidence")
def list_evidence(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(50, ge=1, le=500),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    items = queries.list_evidence(conn, workspace_id, limit=limit)
    conn.commit()
    return queries.to_jsonable({"items": items, "count": len(items)})


@app.get("/v1/evidence/{evidence_id}")
def get_evidence(
    evidence_id: str,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    row = queries.get_evidence(conn, workspace_id, evidence_id)
    conn.commit()
    if row is None:
        raise HTTPException(status_code=404, detail="evidence not found")
    return queries.to_jsonable(row)


@app.post("/v1/evidence", status_code=201)
def register_evidence(
    body: EvidenceCreate,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_write),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    resolved_case_id: str | None = None
    if body.case_id is not None:
        case = queries.get_case(conn, workspace_id, body.case_id)
        if case is None:
            conn.commit()
            raise HTTPException(status_code=404, detail="case not found")
        resolved_case_id = str(case["id"])

    actor_id, actor_label = _actor_for(user)
    try:
        created = queries.create_evidence(
            conn,
            workspace_id,
            sha256=body.sha256,
            size_bytes=body.size_bytes,
            taint=body.taint.value,
            case_id=resolved_case_id,
            storage_path=body.storage_path,
            mime=body.mime,
            original_name=body.original_name,
            origin_uri=body.origin_uri,
            actor_id=actor_id,
            actor_label=actor_label,
            note=body.note,
        )
    except queries.EvidenceAlreadyRegistered as exc:
        conn.rollback()
        raise HTTPException(status_code=409, detail=f"evidence {exc} already registered") from exc
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable(created)


@app.get("/v1/approvals")
def list_approvals(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(200, ge=1, le=500),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    items = queries.list_approvals(conn, workspace_id, limit=limit)
    conn.commit()
    return queries.to_jsonable({"items": items, "count": len(items)})


# -- cases ------------------------------------------------------------------

@app.get("/v1/cases")
def cases(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(100, ge=1, le=500),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    items = queries.list_cases(conn, workspace_id, limit=limit)
    conn.commit()
    return queries.to_jsonable({"items": items, "count": len(items)})


@app.post("/v1/cases")
def create_case(
    body: CaseCreate,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_write),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    actor_id, actor_label = _actor_for(user)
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
        queries.write_audit(
            conn,
            workspace_id,
            actor_id=actor_id,
            actor_label=actor_label,
            action="case.created",
            resource_type="investigation_case",
            resource_id=str(case["id"]),
            detail={"code": case["code"], "title": case["title"]},
        )
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable(case)


@app.get("/v1/cases/{ref}")
def get_case(
    ref: str,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    case = queries.get_case(conn, workspace_id, ref)
    conn.commit()
    if case is None:
        raise HTTPException(status_code=404, detail="case not found")
    return queries.to_jsonable(case)


@app.get("/v1/cases/{ref}/observations")
def case_observations(
    ref: str,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(200, ge=1, le=2000),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    case = queries.get_case(conn, workspace_id, ref)
    if case is None:
        conn.commit()
        raise HTTPException(status_code=404, detail="case not found")
    rows = queries.case_observations(conn, str(case["id"]), limit=limit)
    conn.commit()
    return queries.to_jsonable({"case_id": case["id"], "items": rows, "count": len(rows)})


# -- entities ---------------------------------------------------------------

@app.get("/v1/entities/{kind}/{value:path}/observations")
def entity_observations(
    kind: str,
    value: str,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(100, ge=1, le=1000),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    try:
        found = queries.get_entity(conn, kind, value, workspace_id=workspace_id)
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
def entity_neighbors(
    kind: str,
    value: str,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(100, ge=1, le=1000),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    try:
        found = queries.get_entity(conn, kind, value, workspace_id=workspace_id)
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
def entity(
    kind: str,
    value: str,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    try:
        found = queries.get_entity(conn, kind, value, workspace_id=workspace_id)
    except (NormalizationError, ValueError) as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    conn.commit()
    if found is None:
        raise HTTPException(status_code=404, detail="entity not found")
    return queries.to_jsonable(found)


# -- observations -----------------------------------------------------------

@app.get("/v1/observations/{observation_id}")
def observation(
    observation_id: str,
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    row = queries.get_observation(conn, observation_id, workspace_id=workspace_id)
    conn.commit()
    if row is None:
        raise HTTPException(status_code=404, detail="observation not found")
    return queries.to_jsonable(row)


@app.post("/v1/observations")
def ingest(
    body: Any = Body(...),
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_write),
) -> dict[str, Any]:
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

    workspace_id = _resolve_workspace(conn, user)
    _, actor_label = _actor_for(user)
    try:
        results = ingest_envelopes(conn, envelopes, workspace_id, actor_label=actor_label)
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
    user: dict[str, Any] | None = Depends(require_user),
    limit: int = Query(50, ge=1, le=500),
    meili: bool = Query(True),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    result = SearchRouter(prefer_meili=meili).search(
        conn, q, limit=limit, workspace_id=workspace_id
    )
    conn.commit()
    return queries.to_jsonable(result)


@app.get("/v1/tools")
def tools(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_user),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    rows = conn.execute(
        """
        SELECT name, kind, version, taint_max, enabled, health, manifest
        FROM tool WHERE workspace_id = %s ORDER BY name
        """,
        (workspace_id,),
    ).fetchall()
    conn.commit()
    return queries.to_jsonable({"items": [dict(r) for r in rows], "count": len(rows)})


@app.post("/v1/tools/sync")
def sync_tools(
    conn=Depends(get_conn),
    user: dict[str, Any] | None = Depends(require_write),
) -> dict[str, Any]:
    workspace_id = _resolve_workspace(conn, user)
    actor_id, actor_label = _actor_for(user)
    try:
        counts = registry.sync_tools(conn, workspace_id)
        queries.write_audit(
            conn,
            workspace_id,
            actor_id=actor_id,
            actor_label=actor_label,
            action="tools.synced",
            resource_type="tool",
            detail=counts,
        )
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conn.commit()
    return queries.to_jsonable({"synced": counts})


from .routes.entities import router as _entities_router  # noqa: E402
from .routes.graph import router as _graph_router  # noqa: E402

app.include_router(_graph_router)
app.include_router(_entities_router)
