"""MERIDIAN command-line interface.

A thin, scriptable skin over the fabric. Every command emits JSON on stdout so
it composes with `jq` and shell pipelines; diagnostics go to stderr.

Usage (from the repository root):

    python -m packages.cli.meridian ingest sample.json
    python -m packages.cli.meridian entity show email:jsmith@acme.example
    python -m packages.cli.meridian search "acme"
    python -m packages.cli.meridian case list
    python -m packages.cli.meridian case create --code MRD-2026-0002 ...

Database errors are reported as a single JSON object with an `error` field and
a non-zero exit code, so callers never have to parse a traceback.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from ..core.models import ObservationEnvelope, parse_observation_file
from ..fabric import queries
from ..fabric.db import connect
from ..fabric.search import search_all
from ..fabric.writer import ensure_workspace, ingest_envelopes


def _emit(value: Any) -> None:
    json.dump(value, sys.stdout, indent=2, default=str)
    sys.stdout.write("\n")


def _fail(message: str, code: int = 1) -> int:
    json.dump({"error": message}, sys.stderr)
    sys.stderr.write("\n")
    return code


def _workspace(conn) -> str:
    workspace_id = ensure_workspace(conn)
    conn.commit()
    return workspace_id


# -- ingest -----------------------------------------------------------------

def _load_envelopes(path: Path) -> list[ObservationEnvelope]:
    if str(path) == "-":
        return parse_observation_file(sys.stdin.read())
    return parse_observation_file(path.read_text(encoding="utf-8"))


def cmd_ingest(args: argparse.Namespace) -> int:
    path = Path(args.file)
    try:
        envelopes = _load_envelopes(path)
    except FileNotFoundError:
        return _fail(f"file not found: {path}", 2)
    except Exception as exc:  # malformed JSON / envelope
        return _fail(f"invalid observation input: {exc}", 2)

    if not envelopes:
        _emit({"items": [], "count": 0, "deduplicated": 0})
        return 0

    with connect() as conn:
        workspace_id = _workspace(conn)
        results = ingest_envelopes(conn, envelopes, workspace_id, actor_label=args.actor)
        conn.commit()

    _emit(
        {
            "items": [r.to_dict() for r in results],
            "count": len(results),
            "deduplicated": sum(1 for r in results if r.deduplicated),
        }
    )
    return 0


# -- entity -----------------------------------------------------------------

def _split_key(parts: Sequence[str]) -> tuple[str, str]:
    if len(parts) == 2:
        return parts[0], parts[1]
    if len(parts) == 1 and ":" in parts[0]:
        kind, _, value = parts[0].partition(":")
        return kind, value
    raise ValueError("expected '<kind> <value>' or '<kind>:<value>'")


def cmd_entity_show(args: argparse.Namespace) -> int:
    try:
        kind, value = _split_key(args.key)
    except ValueError as exc:
        return _fail(str(exc), 2)

    with connect() as conn:
        found = queries.get_entity(conn, kind, value)
        if found is None:
            conn.commit()
            return _fail(f"entity not found: {kind}:{value}", 3)
        observations = queries.entity_observations(conn, str(found["id"]), limit=args.limit)
        neighbors = queries.entity_neighbors(conn, str(found["id"]), limit=args.limit)
        conn.commit()

    found = queries.to_jsonable(found)
    found["observations"] = queries.to_jsonable(observations)
    found["neighbors"] = queries.to_jsonable(neighbors)
    _emit(found)
    return 0


def cmd_entity_observations(args: argparse.Namespace) -> int:
    try:
        kind, value = _split_key(args.key)
    except ValueError as exc:
        return _fail(str(exc), 2)

    with connect() as conn:
        found = queries.get_entity(conn, kind, value)
        if found is None:
            conn.commit()
            return _fail(f"entity not found: {kind}:{value}", 3)
        rows = queries.entity_observations(conn, str(found["id"]), limit=args.limit)
        conn.commit()

    _emit({"entity_id": found["id"], "items": queries.to_jsonable(rows), "count": len(rows)})
    return 0


# -- search -----------------------------------------------------------------

def cmd_search(args: argparse.Namespace) -> int:
    with connect() as conn:
        result = search_all(conn, args.query, limit=args.limit, prefer_meili=not args.no_meili)
        conn.commit()
    _emit(queries.to_jsonable(result))
    return 0


# -- case -------------------------------------------------------------------

def cmd_case_list(args: argparse.Namespace) -> int:
    with connect() as conn:
        workspace_id = _workspace(conn)
        rows = queries.list_cases(conn, workspace_id, limit=args.limit)
        conn.commit()
    _emit({"items": queries.to_jsonable(rows), "count": len(rows)})
    return 0


def cmd_case_show(args: argparse.Namespace) -> int:
    with connect() as conn:
        workspace_id = _workspace(conn)
        case = queries.get_case(conn, workspace_id, args.ref)
        if case is None:
            conn.commit()
            return _fail(f"case not found: {args.ref}", 3)
        observations = queries.case_observations(conn, str(case["id"]), limit=args.limit)
        conn.commit()
    case = queries.to_jsonable(case)
    case["observations"] = queries.to_jsonable(observations)
    _emit(case)
    return 0


def cmd_case_create(args: argparse.Namespace) -> int:
    with connect() as conn:
        workspace_id = _workspace(conn)
        try:
            case = queries.create_case(
                conn,
                workspace_id,
                code=args.code,
                title=args.title,
                legal_basis=args.legal_basis,
                auth_reference=args.auth_reference,
                client_ref=args.client_ref,
                jurisdiction=args.jurisdiction,
                classification=args.classification,
                scope_note=args.scope_note,
            )
        except Exception as exc:
            conn.rollback()
            return _fail(f"could not create case: {exc}", 4)
        conn.commit()
    _emit(queries.to_jsonable(case))
    return 0


# -- parser -----------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="meridian", description="MERIDIAN local console CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="ingest one observation file")
    p_ingest.add_argument("file", help="JSON file (one, list, {observations:[]}, or NDJSON); '-' for stdin")
    p_ingest.add_argument("--actor", default="cli", help="actor label recorded in the audit log")
    p_ingest.set_defaults(func=cmd_ingest)

    p_entity = sub.add_parser("entity", help="entity inspection")
    entity_sub = p_entity.add_subparsers(dest="entity_command", required=True)

    p_show = entity_sub.add_parser("show", help="show an entity with its evidence and neighbors")
    p_show.add_argument("key", nargs="+", help="'<kind> <value>' or '<kind>:<value>'")
    p_show.add_argument("--limit", type=int, default=100)
    p_show.set_defaults(func=cmd_entity_show)

    p_obs = entity_sub.add_parser("observations", help="list observations mentioning an entity")
    p_obs.add_argument("key", nargs="+", help="'<kind> <value>' or '<kind>:<value>'")
    p_obs.add_argument("--limit", type=int, default=100)
    p_obs.set_defaults(func=cmd_entity_observations)

    p_search = sub.add_parser("search", help="search observations and entities")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=50)
    p_search.add_argument("--no-meili", action="store_true", help="force the Postgres backend")
    p_search.set_defaults(func=cmd_search)

    p_case = sub.add_parser("case", help="case management")
    case_sub = p_case.add_subparsers(dest="case_command", required=True)

    p_list = case_sub.add_parser("list", help="list cases")
    p_list.add_argument("--limit", type=int, default=100)
    p_list.set_defaults(func=cmd_case_list)

    p_case_show = case_sub.add_parser("show", help="show a case and its observations")
    p_case_show.add_argument("ref", help="case code or id")
    p_case_show.add_argument("--limit", type=int, default=200)
    p_case_show.set_defaults(func=cmd_case_show)

    p_create = case_sub.add_parser("create", help="create a case")
    p_create.add_argument("--code", required=True)
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--legal-basis", required=True)
    p_create.add_argument("--auth-reference", required=True)
    p_create.add_argument("--client-ref")
    p_create.add_argument("--jurisdiction")
    p_create.add_argument("--classification", default="confidential")
    p_create.add_argument("--scope-note")
    p_create.set_defaults(func=cmd_case_create)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # connection refused, etc.
        return _fail(f"{type(exc).__name__}: {exc}", 1)


if __name__ == "__main__":
    raise SystemExit(main())
