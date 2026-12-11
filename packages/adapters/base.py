"""MERIDIAN adapter SDK.

An adapter is the only way external data enters the fabric. It declares what it
is allowed to do in a Manifest, and every byte it fetches goes through Context,
which enforces the same rules the policy engine enforces — defence in depth.

Design constraints:
  * standard library only (no requests) so the SDK runs anywhere Python does;
  * the manifest is the contract, not documentation;
  * the taint vocabulary is enforced here, in SQL, and in OPA together;
  * deterministic, hashable output so re-runs are idempotent.

A minimal adapter:

    from base import Adapter, Context, Manifest, Observation

    class MyAdapter(Adapter):
        manifest = Manifest(
            name="my_adapter", version="1.0.0", kind="http_api",
            taint_max="A", hosts=["api.example.org"], rate_limit_rps=1.0,
        )
        def run(self, ctx: Context):
            data = ctx.get_json("https://api.example.org/items")
            for item in data:
                yield Observation(
                    adapter=self.manifest.name,
                    adapter_version=self.manifest.version,
                    source_uri="https://api.example.org/items",
                    source_hash=ctx.last_hash,
                    taint="A",
                    payload={"kind": "item", "value": item},
                )
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

SCHEMA_VERSION = "observation/1"
TAINT_RANK = {"A": 0, "B": 1, "C": 2}
# Tiers that may be emitted and persisted. C (breach content, credentials
# included) is retained deliberately; keep in sync with STORABLE_TAINTS in
# packages/core/vocab.py, the CHECK constraints in sql/, and storable_taints
# in policy/meridian.rego.
_STORABLE = {"A", "B", "C"}

# Exit code used when an adapter cannot run because an external tool is absent.
# The run is a structured `blocked` result, not a crash; callers can branch on it.
EXIT_BLOCKED = 3

# Egress anonymity defaults. These are deliberately not "MERIDIAN/..." because a
# distinctive UA is a fingerprint that links every request to this deployment.
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; rv:128.0) Gecko/20100101 Firefox/128.0"
)
DEFAULT_ACCEPT_LANGUAGE = "en-US,en;q=0.9"
MAX_REDIRECTS = 5

PAYLOAD_EXTENSIONS = {
    "zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "xz",
    "sql", "csv", "tsv", "dump", "bak", "db", "sqlite",
    "pst", "ost", "mbox", "eml",
    "img", "iso", "vhd", "vhdx",
    "exe", "dll", "bin",
}
PAYLOAD_MIME_FRAGMENTS = (
    "application/zip", "application/x-7z", "application/x-rar",
    "application/x-tar", "application/gzip", "application/x-sql",
    "application/vnd.ms-outlook", "application/octet-stream",
    "application/x-msdownload",
)

_HEX64 = re.compile(r"^[a-f0-9]{64}$")

log = logging.getLogger("meridian.adapter")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class AdapterError(RuntimeError):
    """Base class for adapter failures. Never swallowed silently."""


class ManifestError(AdapterError):
    pass


class TaintViolation(AdapterError):
    pass


class EgressError(AdapterError):
    pass


class PolicyDenied(AdapterError):
    pass


class BlockedError(AdapterError):
    """The adapter cannot run because a required external binary is missing.

    This is deliberately distinct from a generic failure: a blocked adapter is a
    normal, reportable state (the tool is not installed) that the UI renders as
    `blocked` rather than as an error traceback.
    """

    def __init__(self, message: str, *, missing: Iterable[str] = (), adapter: str | None = None):
        super().__init__(message)
        self.missing = tuple(missing)
        self.adapter = adapter

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "blocked",
            "adapter": self.adapter,
            "missing": list(self.missing),
            "reason": str(self),
        }


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Manifest:
    name: str
    version: str
    kind: str                       # http_api | cli | browser | local | service
    taint_max: str
    description: str = ""
    source: str = ""                # upstream project / endpoint family
    license: str = ""
    hosts: tuple[str, ...] = ()     # allowlist: "api.x.org" or ".x.org"
    rate_limit_rps: float = 1.0
    timeout_s: float = 30.0
    max_bytes: int = 10 * 1024 * 1024
    requires: tuple[str, ...] = ()  # external binaries, if any
    params: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name or not re.match(r"^[a-z][a-z0-9_]*$", self.name):
            raise ManifestError(f"invalid adapter name: {self.name!r}")
        if not re.match(r"^\d+\.\d+\.\d+$", self.version):
            raise ManifestError(f"{self.name}: version must be semver, got {self.version!r}")
        if self.kind not in {"http_api", "cli", "browser", "local", "service"}:
            raise ManifestError(f"{self.name}: bad kind {self.kind!r}")
        if self.taint_max not in _STORABLE:
            raise ManifestError(
                f"{self.name}: taint_max must be one of {'/'.join(sorted(_STORABLE))}"
            )
        if self.rate_limit_rps <= 0:
            raise ManifestError(f"{self.name}: rate_limit_rps must be > 0")
        if self.max_bytes <= 0:
            raise ManifestError(f"{self.name}: max_bytes must be > 0")

    def allows_host(self, host: str) -> bool:
        host = host.lower()
        for entry in self.hosts:
            entry = entry.lower()
            if entry.startswith("."):
                if host == entry[1:] or host.endswith(entry):
                    return True
            elif host == entry:
                return True
        return not self.hosts  # empty allowlist means "any http(s) host"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["hosts"] = list(self.hosts)
        d["requires"] = list(self.requires)
        d["params"] = dict(self.params)
        return d


# ---------------------------------------------------------------------------
# Observation envelope
# ---------------------------------------------------------------------------

@dataclass
class Observation:
    adapter: str
    adapter_version: str
    source_uri: str
    source_hash: str
    taint: str
    payload: dict[str, Any]
    observed_at: str | None = None
    legal_basis: str | None = None
    case_id: str | None = None
    schema_version: str = SCHEMA_VERSION

    def envelope(self, *, collected_at: str | None = None) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "adapter": self.adapter,
            "adapter_version": self.adapter_version,
            "case_id": self.case_id,
            "source_uri": self.source_uri,
            "source_hash": self.source_hash,
            "collected_at": collected_at or now_iso(),
            "observed_at": self.observed_at,
            "taint": self.taint,
            "legal_basis": self.legal_basis,
            "payload": self.payload,
        }


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> str:
    """Stable JSON: sorted keys, no whitespace, unicode preserved."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def stable_hash(payload: Mapping[str, Any]) -> str:
    """Hash a normalized item for idempotent ingest.

    `collected_at` is excluded on purpose: it changes every run, and including it
    would defeat the `(adapter, source_hash)` dedupe in the fabric.
    """
    if not isinstance(payload, Mapping):
        raise AdapterError("stable_hash expects a mapping")
    doc = {k: v for k, v in payload.items() if k != "collected_at"}
    return sha256_bytes(canonical_json(doc).encode("utf-8"))


# ---------------------------------------------------------------------------
# External binaries
# ---------------------------------------------------------------------------

def missing_binaries(
    names: Iterable[str],
    *,
    resolver: Any | None = None,
) -> tuple[str, ...]:
    """Return the subset of `names` not resolvable to an executable.

    `resolver` is injectable so tests never depend on what is installed on the
    machine running them.
    """
    find = resolver or shutil.which
    missing: list[str] = []
    for name in names:
        try:
            found = find(name)
        except (OSError, TypeError):
            found = None
        if not found:
            missing.append(name)
    return tuple(missing)


def require_binaries(
    names: Iterable[str],
    *,
    adapter: str | None = None,
    resolver: Any | None = None,
) -> tuple[str, ...]:
    """Raise `BlockedError` if any binary is absent; return the resolved names."""
    names = tuple(names)
    missing = missing_binaries(names, resolver=resolver)
    if missing:
        label = adapter or "adapter"
        raise BlockedError(
            f"{label}: required binary not found: {', '.join(missing)}",
            missing=missing,
            adapter=adapter,
        )
    return names


@dataclass
class CliResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    duration_s: float = 0.0
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def to_dict(self) -> dict[str, Any]:
        return {
            "argv": list(self.argv),
            "returncode": self.returncode,
            "timed_out": self.timed_out,
            "duration_s": round(self.duration_s, 3),
            "stdout_bytes": len(self.stdout.encode("utf-8")),
            "stderr_bytes": len(self.stderr.encode("utf-8")),
        }


def _to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def run_cli(
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    input_text: str | None = None,
    cwd: str | os.PathLike[str] | None = None,
    check: bool = False,
) -> CliResult:
    """Run a subprocess without a shell and normalise its result.

    Adapters use this instead of `subprocess` directly so that timeouts, missing
    binaries, and decoding are handled the same way everywhere. Network-capable
    CLIs receive `Context.proxy_env()`; this function never injects clearnet.
    """
    argv = tuple(str(a) for a in argv)
    started = time.monotonic()
    try:
        proc = subprocess.run(
            list(argv),
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=dict(env) if env is not None else None,
            cwd=str(cwd) if cwd is not None else None,
        )
    except FileNotFoundError as exc:
        raise BlockedError(
            f"binary not found: {argv[0]}",
            missing=(argv[0],),
        ) from exc
    except subprocess.TimeoutExpired as exc:
        result = CliResult(
            argv=argv,
            returncode=-1,
            stdout=_to_text(exc.stdout),
            stderr=_to_text(exc.stderr) or f"timed out after {timeout}s",
            duration_s=time.monotonic() - started,
            timed_out=True,
        )
        if check:
            raise AdapterError(f"{argv[0]} timed out after {timeout}s")
        return result

    result = CliResult(
        argv=argv,
        returncode=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        duration_s=time.monotonic() - started,
    )
    if check and not result.ok:
        raise AdapterError(
            f"{argv[0]} exited {result.returncode}: {result.stderr.strip()[:400]}"
        )
    return result


# ---------------------------------------------------------------------------
# Rate limiting & egress
# ---------------------------------------------------------------------------

class TokenBucket:
    """Monotonic token bucket. Thread-safe enough for one adapter process."""

    def __init__(self, rate: float, capacity: float | None = None):
        if rate <= 0:
            raise ValueError("rate must be > 0")
        self.rate = float(rate)
        self.capacity = float(capacity if capacity is not None else max(1.0, rate))
        self._tokens = self.capacity
        self._last = time.monotonic()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last
        if elapsed > 0:
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
            self._last = now

    def acquire(self, tokens: float = 1.0, timeout: float | None = None) -> None:
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            self._refill()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return
            wait = (tokens - self._tokens) / self.rate
            if deadline is not None and time.monotonic() + wait > deadline:
                raise EgressError(f"rate limit timeout after {timeout}s")
            time.sleep(min(wait, 0.5))


@dataclass
class HttpResponse:
    url: str
    status: int
    headers: Mapping[str, str]
    body: bytes
    sha256: str

    @property
    def content_type(self) -> str:
        return (self.headers.get("content-type") or "").split(";")[0].strip().lower()

    def text(self) -> str:
        charset = "utf-8"
        ct = self.headers.get("content-type", "")
        m = re.search(r"charset=([\w-]+)", ct, re.I)
        if m:
            charset = m.group(1)
        return self.body.decode(charset, errors="replace")

    def json(self) -> Any:
        return json.loads(self.text())


def _extension(url: str) -> str:
    path = urllib.parse.urlsplit(url).path
    name = path.rsplit("/", 1)[-1]
    if "." not in name:
        return ""
    return name.rsplit(".", 1)[-1].lower()


def redact_url(url: str) -> str:
    """Drop query and fragment so secrets/tokens never reach logs or errors."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or "?"
    if parts.port:
        host = f"{host}:{parts.port}"
    suffix = "?<redacted>" if parts.query else ""
    return f"{parts.scheme}://{host}{parts.path}{suffix}"


def _parse_socks_addr(socks_host: str) -> tuple[str, int]:
    if ":" not in socks_host:
        socks_host = f"{socks_host}:9050"
    host, port = socks_host.rsplit(":", 1)
    return host, int(port)


class _GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-runs the egress guard on every redirect target.

    urllib follows redirects by default. Without this, an allowlisted host
    could 302 the fetcher to an unlisted host (or to a payload URL) and the
    allowlist would never be consulted again.
    """

    max_repeats = MAX_REDIRECTS
    max_redirections = MAX_REDIRECTS

    def __init__(self, validate):
        super().__init__()
        self._validate = validate

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._validate(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

class Context:
    """Governed I/O handed to every adapter run.

    Nothing in an adapter should touch the network or disk directly; it uses
    this object so that kill switches, allowlists, rate limits, payload gates
    and hashing are applied uniformly.
    """

    def __init__(
        self,
        manifest: Manifest,
        *,
        workspace_id: str | None = None,
        case_id: str | None = None,
        legal_basis: str | None = None,
        egress_mode: str | None = None,
        approval_id: str | None = None,
        cas_dir: str | os.PathLike[str] | None = None,
        dry_run: bool = False,
    ):
        self.manifest = manifest
        self.workspace_id = workspace_id
        self.case_id = case_id
        self.legal_basis = legal_basis
        # Maximum anonymity is the default: every adapter fetches through Tor.
        self.egress_mode = (egress_mode or os.getenv("EGRESS_MODE", "tor")).lower()
        self.allow_clearnet = _env_bool("MERIDIAN_ALLOW_CLEARNET", False)
        self.tor_strict = _env_bool("MERIDIAN_TOR_STRICT", False)
        self.allow_http = _env_bool("MERIDIAN_ALLOW_HTTP", False)
        self.tor_socks = os.getenv("TOR_SOCKS", "127.0.0.1:9050")
        self.approval_id = approval_id
        self.dry_run = dry_run
        self.cas_dir = Path(cas_dir or os.getenv("CAS_DIR", "./data/cas"))
        self.user_agent = os.getenv("EGRESS_USER_AGENT", DEFAULT_USER_AGENT)
        self.accept_language = os.getenv(
            "EGRESS_ACCEPT_LANGUAGE", DEFAULT_ACCEPT_LANGUAGE
        )
        self.max_bytes = int(os.getenv("EGRESS_MAX_BYTES", str(manifest.max_bytes)))
        # Tor's IsolateSOCKSAuth derives a separate circuit for each
        # username/password pair. Random per-run credentials mean concurrent
        # adapter runs never share a circuit, so one run cannot be correlated
        # with another even through the same SOCKS listener.
        self._socks_user = f"mrd-{secrets.token_hex(8)}"
        self._socks_pass = secrets.token_hex(16)
        self._tor_checked = False
        self._buckets: dict[str, TokenBucket] = {}
        self._last_hash: str | None = None
        self._last_url: str | None = None
        self.emitted: list[dict[str, Any]] = []

        if self.egress_mode not in {"direct", "tor"}:
            raise EgressError(f"unknown EGRESS_MODE={self.egress_mode!r}")
        if self.egress_mode == "direct" and not self.allow_clearnet:
            raise EgressError(
                "direct egress is disabled (fail-closed): traffic would bypass Tor. "
                "Set MERIDIAN_ALLOW_CLEARNET=1 only after deliberately accepting "
                "that loss of anonymity."
            )
        # Sensitive tiers (B, C) must not de-anonymise the operator: they egress
        # through Tor only, whatever EGRESS_MODE says.
        if manifest.taint_max in {"B", "C"} and self.egress_mode != "tor":
            raise EgressError(
                f"{manifest.name}: Tier-{manifest.taint_max} adapter requires "
                f"EGRESS_MODE=tor"
            )

    # -- helpers -----------------------------------------------------------

    @property
    def last_hash(self) -> str:
        if not self._last_hash:
            raise AdapterError("no request has been made yet")
        return self._last_hash

    @property
    def last_url(self) -> str:
        if not self._last_url:
            raise AdapterError("no request has been made yet")
        return self._last_url

    # -- proxy helpers -----------------------------------------------------

    @property
    def socks_url(self) -> str:
        return f"socks5h://{self.tor_socks}"

    def proxy_env(self, base: Mapping[str, str] | None = None) -> dict[str, str]:
        """Environment for an external CLI that must egress through Tor.

        `socks5h://` keeps DNS resolution at the exit node. Both upper- and
        lowercase names are set because tools disagree about which they honour.
        """
        env = dict(os.environ if base is None else base)
        url = self.socks_url
        for key in (
            "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy",
            "HTTPS_PROXY", "https_proxy",
        ):
            env[key] = url
        env["NO_PROXY"] = ""
        env["no_proxy"] = ""
        env["EGRESS_MODE"] = "tor"
        return env

    def require_tor(self) -> str:
        """Assert Tor egress before handing a network-capable CLI the proxy."""
        if self.egress_mode != "tor":
            raise EgressError(
                f"{self.manifest.name}: CLI network egress requires EGRESS_MODE=tor"
            )
        self._ensure_tor()
        return self.socks_url

    def _bucket(self, host: str) -> TokenBucket:
        if host not in self._buckets:
            self._buckets[host] = TokenBucket(self.manifest.rate_limit_rps)
        return self._buckets[host]

    def _guard(self, url: str) -> str:
        if os.getenv("MERIDIAN_EGRESS_KILLSWITCH", "").lower() in {"1", "true", "yes"}:
            raise EgressError("egress kill switch is engaged")
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in {"http", "https"}:
            raise EgressError(f"scheme not allowed: {parts.scheme}")
        host = (parts.hostname or "").lower()
        if not host:
            raise EgressError(f"missing host in {redact_url(url)!r}")
        if not self.manifest.allows_host(host):
            raise EgressError(f"{self.manifest.name}: host not allowlisted: {host}")
        ext = _extension(url)
        if ext in PAYLOAD_EXTENSIONS:
            raise PolicyDenied(f"payload extension forbidden: .{ext}")
        is_onion = host.endswith(".onion")
        # Plaintext HTTP leaks the full request to the exit node and every hop.
        # Onion services encrypt end-to-end, so HTTP there is not a downgrade.
        if parts.scheme == "http" and not is_onion and not self.allow_http:
            raise EgressError(
                f"cleartext HTTP is disabled for {host}; use HTTPS or set "
                "MERIDIAN_ALLOW_HTTP=1 deliberately"
            )
        if self.egress_mode == "tor" and self.tor_strict and not is_onion:
            raise EgressError(
                f"MERIDIAN_TOR_STRICT=1: refusing clearnet host {host}"
            )
        if self.case_id and not self.legal_basis:
            raise PolicyDenied("case-bound run requires a legal_basis")
        return host

    # -- HTTP --------------------------------------------------------------

    def _build_headers(self, headers: Mapping[str, str] | None = None) -> dict[str, str]:
        hdrs = {
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/html;q=0.9, */*;q=0.1",
            "Accept-Language": self.accept_language,
        }
        if headers:
            hdrs.update({k: v for k, v in headers.items()})
        # Callers may add headers but may not replace the browser-like UA.
        hdrs["User-Agent"] = self.user_agent
        return hdrs

    def _ensure_tor(self) -> None:
        """Fail closed before any fetch if the SOCKS proxy is unreachable."""
        if self.egress_mode != "tor" or self._tor_checked:
            return
        host, port = _parse_socks_addr(self.tor_socks)
        try:
            with socket.create_connection((host, port), timeout=5):
                pass
        except OSError as exc:
            raise EgressError(
                f"Tor SOCKS proxy unreachable at {host}:{port}; refusing to "
                f"fall back to clearnet ({exc})"
            ) from exc
        self._tor_checked = True

    def _opener(self) -> urllib.request.OpenerDirector:
        redirect = _GuardedRedirectHandler(self._guard)
        if self.egress_mode == "tor":
            return _tor_opener(
                self.tor_socks,
                username=self._socks_user,
                password=self._socks_pass,
                redirect_handler=redirect,
            )
        return urllib.request.build_opener(redirect)

    def request(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        data: bytes | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        host = self._guard(url)
        self._bucket(host).acquire(timeout=timeout)
        self._ensure_tor()

        hdrs = self._build_headers(headers)
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)

        opener = self._opener()

        try:
            with opener.open(req, timeout=timeout or self.manifest.timeout_s) as resp:
                body = resp.read(self.max_bytes + 1)
                status = resp.status
                resp_headers = dict(resp.headers.items())
        except urllib.error.HTTPError as exc:
            body = exc.read(self.max_bytes + 1)
            status = exc.code
            resp_headers = dict(exc.headers.items()) if exc.headers else {}
        except urllib.error.URLError as exc:
            raise EgressError(
                f"{self.manifest.name}: fetch failed for {redact_url(url)}: "
                f"{exc.reason}"
            ) from exc

        if len(body) > self.max_bytes:
            raise PolicyDenied(
                f"response exceeds max_bytes ({len(body)} > {self.max_bytes})"
            )
        ctype = (resp_headers.get("Content-Type", "") or "").lower()
        for frag in PAYLOAD_MIME_FRAGMENTS:
            if frag in ctype:
                raise PolicyDenied(f"payload content-type forbidden: {ctype}")

        digest = sha256_bytes(body)
        self._last_hash = digest
        self._last_url = url
        return HttpResponse(url=url, status=status, headers=resp_headers,
                            body=body, sha256=digest)

    def get_json(self, url: str, **kwargs: Any) -> Any:
        resp = self.request(url, **kwargs)
        if not 200 <= resp.status < 300:
            raise EgressError(f"HTTP {resp.status} for {redact_url(url)}")
        return resp.json()

    def get_text(self, url: str, **kwargs: Any) -> str:
        resp = self.request(url, **kwargs)
        if not 200 <= resp.status < 300:
            raise EgressError(f"HTTP {resp.status} for {redact_url(url)}")
        return resp.text()

    # -- output ------------------------------------------------------------

    def emit(self, obs: Observation) -> dict[str, Any]:
        if obs.adapter != self.manifest.name:
            raise AdapterError(
                f"observation adapter {obs.adapter!r} != manifest {self.manifest.name!r}"
            )
        if obs.schema_version != SCHEMA_VERSION:
            raise AdapterError(f"bad schema_version {obs.schema_version!r}")
        if obs.taint not in _STORABLE:
            raise TaintViolation(
                f"taint {obs.taint!r} is not storable "
                f"(expected one of {'/'.join(sorted(_STORABLE))})"
            )
        if TAINT_RANK[obs.taint] > TAINT_RANK[self.manifest.taint_max]:
            raise TaintViolation(
                f"{self.manifest.name}: emitted {obs.taint} above ceiling "
                f"{self.manifest.taint_max}"
            )
        if not _HEX64.match(obs.source_hash or ""):
            raise AdapterError("source_hash must be a lowercase sha256 hex digest")
        if not isinstance(obs.payload, dict):
            raise AdapterError("payload must be a JSON object")

        obs.case_id = obs.case_id or self.case_id
        obs.legal_basis = obs.legal_basis or self.legal_basis
        env = obs.envelope()
        self.emitted.append(env)
        return env

    # -- filesystem --------------------------------------------------------

    def temp_dir(self, prefix: str | None = None) -> tempfile.TemporaryDirectory:
        return tempfile.TemporaryDirectory(prefix=f"meridian-{prefix or self.manifest.name}-")

    def store_blob(self, data: bytes, *, mime: str, name: str | None = None) -> Path:
        """Bytes land in CAS; the content gate already ran on fetch."""
        digest = sha256_bytes(data)
        target = self.cas_dir / digest[:2] / digest[2:4] / digest
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)
        return target


# ---------------------------------------------------------------------------
# Tor opener (optional dependency; fails loudly if unavailable)
# ---------------------------------------------------------------------------

def _tor_opener(
    socks_host: str = "127.0.0.1:9050",
    *,
    username: str | None = None,
    password: str | None = None,
    redirect_handler: urllib.request.HTTPRedirectHandler | None = None,
) -> urllib.request.OpenerDirector:
    try:
        import socks  # type: ignore
        import sockshandler  # type: ignore
    except ImportError as exc:
        raise EgressError(
            "Tor egress requires PySocks: pip install pysocks"
        ) from exc
    host, port = _parse_socks_addr(socks_host)
    handler = sockshandler.SocksiPyHandler(
        socks.SOCKS5,
        host,
        port,
        rdns=True,
        username=username,
        password=password,
    )
    handlers: list[Any] = [handler]
    if redirect_handler is not None:
        handlers.append(redirect_handler)
    return urllib.request.build_opener(*handlers)


# ---------------------------------------------------------------------------
# Adapter protocol
# ---------------------------------------------------------------------------

class Adapter:
    manifest: Manifest

    def run(self, ctx: Context) -> Iterable[Observation]:  # pragma: no cover
        raise NotImplementedError

    def collect(self, ctx: Context) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for obs in self.run(ctx):
            out.append(ctx.emit(obs))
        return out


def load_env_file(path: str | os.PathLike[str] = ".env") -> None:
    """Tiny .env loader so adapters run from a shell without extra deps."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def persist_envelopes(
    envelopes: Iterable[Mapping[str, Any]],
    *,
    workspace_slug: str | None = None,
    actor_label: str = "adapter",
) -> list[dict[str, Any]]:
    """Write adapter envelopes to the fabric and return ingest results.

    Imported lazily so the SDK stays dependency-free for offline adapter runs and
    so `base` works whether it is imported as a top-level module or as
    `packages.adapters.base`.
    """
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)

    from packages.core.models import ObservationEnvelope
    from packages.fabric.db import connect
    from packages.fabric.writer import ensure_workspace, ingest_envelopes

    parsed: list[ObservationEnvelope] = []
    for env in envelopes:
        if isinstance(env, ObservationEnvelope):
            parsed.append(env)
        else:
            parsed.append(ObservationEnvelope.from_dict(env))
    if not parsed:
        return []

    with connect() as conn:
        workspace_id = ensure_workspace(conn, slug=workspace_slug)
        results = ingest_envelopes(
            conn, parsed, workspace_id, actor_label=actor_label
        )
        conn.commit()
    return [r.to_dict() for r in results]


def run_adapter(
    adapter: "Adapter | Any",
    argv: Sequence[str] | None = None,
    *,
    description: str | None = None,
    configure: Any | None = None,
) -> int:
    """Shared CLI entrypoint: `python adapter.py --limit 5 --json [--persist]`.

    `adapter` may be an instance, or a callable receiving the parsed namespace
    and returning an instance. `configure` may add adapter-specific arguments
    (for example a file path or a search pattern) before parsing.

    Exit codes: 0 success, 2 adapter/egress error, 3 blocked (missing binary).
    Blocked and error states are structured JSON on stderr, never tracebacks.
    """
    import argparse

    if isinstance(adapter, Adapter):
        label = adapter.manifest.name
    else:
        label = getattr(getattr(adapter, "manifest", None), "name", None) or "adapter"

    parser = argparse.ArgumentParser(
        description=description or f"Run {label}"
    )
    if configure is not None:
        configure(parser)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--case-id", default=None)
    parser.add_argument("--legal-basis", default=None)
    parser.add_argument(
        "--egress-mode", default=None, choices=("tor", "direct"),
        help="override EGRESS_MODE (direct still requires MERIDIAN_ALLOW_CLEARNET=1)",
    )
    parser.add_argument("--json", action="store_true", help="print full JSON envelopes")
    parser.add_argument("--env", default=".env")
    parser.add_argument(
        "--persist", action="store_true",
        help="write envelopes to the fabric (requires a reachable database)",
    )
    parser.add_argument("--workspace", default=None, help="workspace slug for --persist")
    parser.add_argument("--actor", default="adapter", help="audit actor label")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    load_env_file(args.env)

    instance = adapter if isinstance(adapter, Adapter) else adapter(args)
    if not isinstance(instance, Adapter):
        raise TypeError("adapter factory must return an Adapter instance")

    try:
        ctx = Context(
            instance.manifest,
            case_id=args.case_id,
            legal_basis=args.legal_basis,
            egress_mode=args.egress_mode,
        )
        envelopes = instance.collect(ctx)
    except BlockedError as exc:
        payload = exc.to_dict()
        payload["adapter"] = payload.get("adapter") or instance.manifest.name
        json.dump(payload, sys.stderr)
        sys.stderr.write("\n")
        return EXIT_BLOCKED
    except AdapterError as exc:
        json.dump(
            {
                "status": "error",
                "adapter": instance.manifest.name,
                "error": f"{type(exc).__name__}: {exc}",
            },
            sys.stderr,
        )
        sys.stderr.write("\n")
        return 2

    persisted: list[dict[str, Any]] | None = None
    if args.persist:
        try:
            persisted = persist_envelopes(
                envelopes,
                workspace_slug=args.workspace,
                actor_label=args.actor,
            )
        except Exception as exc:  # database unreachable, etc.
            json.dump(
                {
                    "status": "error",
                    "adapter": instance.manifest.name,
                    "error": f"persist failed: {type(exc).__name__}: {exc}",
                },
                sys.stderr,
            )
            sys.stderr.write("\n")
            return 2

    shown = envelopes[: args.limit]
    if args.json:
        out: Any = shown
        if persisted is not None:
            out = {"envelopes": shown, "persisted": persisted}
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(f"{len(envelopes)} observation(s) from {instance.manifest.name}")
        for env in shown:
            print(
                f"  {env['observed_at'] or env['collected_at']}  "
                f"[{env['taint']}]  {json.dumps(env['payload'])[:160]}"
            )
        if persisted is not None:
            deduped = sum(1 for r in persisted if r.get("deduplicated"))
            print(
                f"persisted {len(persisted)} observation(s) "
                f"({deduped} already present)"
            )
    return 0


def adapter_main(adapter: Adapter, argv: Sequence[str] | None = None) -> int:
    """Backwards-compatible alias for `run_adapter`."""
    return run_adapter(adapter, argv)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Tier C is storable, but only within its own ceiling: a Tier-C-capable
    # manifest accepts C, an A-ceiling manifest still refuses to emit it.
    m_c = Manifest(name="selftest_c", version="0.1.0", kind="http_api",
                   taint_max="C")
    ctx_c = Context(m_c)
    ok_c = ctx_c.emit(Observation(adapter="selftest_c", adapter_version="0.1.0",
                                  source_uri="x", source_hash="a" * 64,
                                  taint="C", payload={"kept": True}))
    assert ok_c["taint"] == "C"
    m = Manifest(name="selftest", version="0.1.0", kind="http_api", taint_max="A")
    ctx = Context(m)
    try:
        ctx.emit(Observation(adapter="selftest", adapter_version="0.1.0",
                             source_uri="x", source_hash="c" * 64,
                             taint="C", payload={}))
        raise SystemExit("FAIL: Tier C emitted above an A ceiling")
    except TaintViolation:
        pass
    bucket = TokenBucket(rate=100.0)
    for _ in range(5):
        bucket.acquire()
    ok = ctx.emit(Observation(adapter="selftest", adapter_version="0.1.0",
                              source_uri="x", source_hash="b" * 64,
                              taint="A", payload={"ok": True}))
    assert ok["taint"] == "A"
    print("adapter SDK self-test: OK")
