"""Offline contract tests for the Phase 2 adapters.

Every test here runs without network access and without the external binaries
installed. HTTP adapters are replayed from recorded fixtures by replacing
`Context.get_json`; CLI adapters receive a fake `runner` and `resolver`, so the
real tool is never invoked.

What is asserted:

  * every adapter emits a valid `observation/1` envelope;
  * every new adapter is Tier A and cannot emit B or C;
  * normalised items hash identically across runs (`collected_at` excluded);
  * a missing binary is a structured `blocked` result (exit 3), not a crash;
  * the egress kill switch stops the next request in under a second;
  * CLI parsing is tolerant of real-world banner/blank-line noise;
  * `--persist` writes through the fabric seam, and dry-run is still the default.

Run:
    python3 -m pytest -q tests/test_adapters_contract.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS = ROOT / "packages" / "adapters"
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ADAPTERS))
sys.path.insert(0, str(ROOT))

import archivebox  # noqa: E402
import base as sdk  # noqa: E402
import exiftool  # noqa: E402
import holehe  # noqa: E402
import httpx_probe  # noqa: E402
import ransomlook  # noqa: E402
import ransomwatch  # noqa: E402
import ripgrep  # noqa: E402
import sherlock  # noqa: E402
import subfinder  # noqa: E402
from packages.core.models import ObservationEnvelope  # noqa: E402

NEW_ADAPTERS = (
    ransomwatch,
    ransomlook,
    exiftool,
    ripgrep,
    subfinder,
    httpx_probe,
    sherlock,
    holehe,
    archivebox,
)

CLI_ADAPTERS = (
    ("exiftool", exiftool.Exiftool, ("x.pdf",)),
    ("ripgrep", ripgrep.Ripgrep, ("password", ("x.txt",))),
    ("subfinder", subfinder.Subfinder, ("example.org",)),
    ("httpx", httpx_probe.HttpxProbe, (("https://example.org",),)),
    ("sherlock", sherlock.Sherlock, ("alice",)),
    ("holehe", holehe.Holehe, ("analyst@example.org",)),
    ("archivebox", archivebox.Archivebox, ((),)),
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def _env(**values):
    """Temporarily set/clear env vars; None clears."""
    saved = {k: os.environ.get(k) for k in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _fixture(*parts: str) -> str:
    return (FIXTURES.joinpath(*parts)).read_text()


def _json(*parts: str):
    return json.loads(_fixture(*parts))


def _ctx(manifest: sdk.Manifest, **kwargs) -> sdk.Context:
    """Tor-mode context with the SOCKS reachability probe stubbed out.

    `TOR_SOCKS` is pinned so the suite is deterministic even when the developer
    shell (or a previously imported `.env`) points at another listener.
    """
    with _env(TOR_SOCKS="127.0.0.1:9050"):
        ctx = sdk.Context(manifest, egress_mode="tor", **kwargs)
    ctx._ensure_tor = lambda: None  # type: ignore[method-assign]
    return ctx


def _fake_runner(stdout: str, *, returncode: int = 0, stderr: str = "",
                 timed_out: bool = False):
    calls: list[dict] = []

    def runner(argv, **kwargs):
        calls.append({"argv": list(argv), "kwargs": kwargs})
        return sdk.CliResult(
            argv=tuple(argv),
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
            timed_out=timed_out,
        )

    return runner, calls


def _found(name: str):
    return f"/usr/bin/{name}"


def _assert_metadata_only(test: unittest.TestCase, payload: dict) -> None:
    """No observation may carry file contents, bodies, or a stored blob."""
    test.assertFalse(
        any(
            key in payload
            for key in (
                "content", "body", "bytes", "blob", "data_blob", "html",
                "raw", "response_body",
            )
        ),
        f"payload carries content-like keys: {sorted(payload)}",
    )
    for value in payload.values():
        test.assertNotIsInstance(value, (bytes, bytearray))


class _DummyAdapter(sdk.Adapter):
    manifest = sdk.Manifest(
        name="dummy_contract",
        version="1.0.0",
        kind="local",
        taint_max="A",
    )

    def run(self, ctx: sdk.Context):
        yield sdk.Observation(
            adapter=self.manifest.name,
            adapter_version=self.manifest.version,
            source_uri="local://fixture",
            source_hash="c" * 64,
            taint="A",
            payload={"kind": "test"},
        )


# ---------------------------------------------------------------------------
# Envelope contract
# ---------------------------------------------------------------------------

class EnvelopeContractTests(unittest.TestCase):
    def _http_envelopes(self, module, fixture_parts):
        data = _json(*fixture_parts)
        ctx = _ctx(module.MANIFEST)
        ctx.get_json = lambda url, **kw: data  # type: ignore[method-assign]
        return module.Ransomwatch().collect(ctx) if module is ransomwatch else module.Ransomlook().collect(ctx)

    def _assert_envelope(self, env: dict, manifest: sdk.Manifest) -> None:
        parsed = ObservationEnvelope.from_dict(env)
        self.assertEqual(env["schema_version"], "observation/1")
        self.assertEqual(env["adapter"], manifest.name)
        self.assertEqual(env["adapter_version"], manifest.version)
        self.assertEqual(env["taint"], "A")
        self.assertRegex(env["source_hash"], r"^[0-9a-f]{64}$")
        self.assertIsInstance(env["payload"], dict)
        self.assertTrue(env["source_uri"])
        self.assertEqual(parsed.taint, "A")
        _assert_metadata_only(self, env["payload"])

    def test_ransomwatch_fixture_envelopes_are_valid(self):
        envelopes = self._http_envelopes(ransomwatch, ("ransomwatch", "posts.json"))
        # Three dict records; the trailing string is skipped, not fatal.
        self.assertEqual(len(envelopes), 3)
        for env in envelopes:
            self._assert_envelope(env, ransomwatch.MANIFEST)
            self.assertEqual(env["payload"]["files"], [])
            self.assertEqual(env["payload"]["kind"], "dls_claim")

    def test_ransomlook_fixture_envelopes_are_valid(self):
        envelopes = self._http_envelopes(ransomlook, ("ransomlook", "recent.json"))
        self.assertEqual(len(envelopes), 2)
        for env in envelopes:
            self._assert_envelope(env, ransomlook.MANIFEST)
            self.assertEqual(env["payload"]["kind"], "dls_claim")
            self.assertEqual(env["payload"]["files"], [])

    def test_wrapped_payload_is_unwrapped(self):
        # The fixture is {"data": [...]}; a bare list must work too.
        ctx = _ctx(ransomlook.MANIFEST)
        ctx.get_json = lambda url, **kw: _json("ransomlook", "recent.json")["data"]  # type: ignore[method-assign]
        self.assertEqual(len(ransomlook.Ransomlook().collect(ctx)), 2)

    def test_unexpected_payload_type_is_an_error(self):
        for module in (ransomwatch, ransomlook):
            ctx = _ctx(module.MANIFEST)
            ctx.get_json = lambda url, **kw: {"unexpected": True}  # type: ignore[method-assign]
            adapter = module.Ransomwatch() if module is ransomwatch else module.Ransomlook()
            with self.subTest(adapter=module.MANIFEST.name):
                with self.assertRaises(ValueError):
                    list(adapter.collect(ctx))

    def test_all_new_adapters_are_tier_a(self):
        for module in NEW_ADAPTERS:
            with self.subTest(adapter=module.MANIFEST.name):
                self.assertEqual(module.MANIFEST.taint_max, "A")
                self.assertIn(module.MANIFEST.kind, {"http_api", "cli", "service"})
                self.assertNotIn("C", {module.MANIFEST.taint_max})

    def test_taint_ceiling_blocks_b_and_c(self):
        for module in NEW_ADAPTERS:
            ctx = _ctx(module.MANIFEST)
            for taint in ("B", "C"):
                obs = sdk.Observation(
                    adapter=module.MANIFEST.name,
                    adapter_version=module.MANIFEST.version,
                    source_uri="local://x",
                    source_hash="a" * 64,
                    taint=taint,
                    payload={"kind": "x"},
                )
                with self.subTest(adapter=module.MANIFEST.name, taint=taint):
                    with self.assertRaises(sdk.TaintViolation):
                        ctx.emit(obs)


# ---------------------------------------------------------------------------
# Stable hashes / idempotency
# ---------------------------------------------------------------------------

class StableHashTests(unittest.TestCase):
    def test_collected_at_is_excluded(self):
        a = {"kind": "x", "collected_at": "2026-01-01T00:00:00+00:00", "n": 1}
        b = {"n": 1, "kind": "x", "collected_at": "2026-12-31T23:59:59+00:00"}
        self.assertEqual(sdk.stable_hash(a), sdk.stable_hash(b))

    def test_key_order_is_irrelevant(self):
        self.assertEqual(
            sdk.stable_hash({"a": 1, "b": {"c": 2}}),
            sdk.stable_hash({"b": {"c": 2}, "a": 1}),
        )

    def test_ransomwatch_replays_hash_identically(self):
        items = [i for i in _json("ransomwatch", "posts.json") if isinstance(i, dict)]
        with mock.patch.object(ransomwatch, "now_iso", return_value="2026-01-01T00:00:00+00:00"):
            first = [sdk.stable_hash(ransomwatch.normalize(i)) for i in items]
        with mock.patch.object(ransomwatch, "now_iso", return_value="2026-12-31T00:00:00+00:00"):
            second = [sdk.stable_hash(ransomwatch.normalize(i)) for i in items]
        self.assertEqual(first, second)
        self.assertEqual(len(set(first)), len(first), "distinct claims must not collide")

    def test_ransomlook_replays_hash_identically(self):
        items = _json("ransomlook", "recent.json")["data"]
        with mock.patch.object(ransomlook, "now_iso", return_value="2026-01-01T00:00:00+00:00"):
            first = [sdk.stable_hash(ransomlook.normalize(i)) for i in items]
        with mock.patch.object(ransomlook, "now_iso", return_value="2026-12-31T00:00:00+00:00"):
            second = [sdk.stable_hash(ransomlook.normalize(i)) for i in items]
        self.assertEqual(first, second)

    def test_every_normalizer_replays_hash_identically(self):
        meta = _json("cli", "exiftool.json")[0]
        rg = ripgrep.parse_rg_jsonl(_fixture("cli", "rg.jsonl"))[0]
        sf = subfinder.parse_jsonl(_fixture("cli", "subfinder.jsonl"))[0]
        hx = httpx_probe.parse_jsonl(_fixture("cli", "httpx.jsonl"))[0]
        sh = sherlock.parse_found(_fixture("cli", "sherlock.txt"))[0]
        ho = holehe.parse_used(_fixture("cli", "holehe.txt"))[0]
        ab = archivebox.parse_index(_fixture("cli", "archivebox.json"))[0]

        cases = (
            (exiftool, lambda: exiftool.normalize_metadata(meta, path="sample.pdf")),
            (ripgrep, lambda: ripgrep.normalize_match(rg, pattern="password")),
            (subfinder, lambda: subfinder.normalize(sf, domain="example.org")),
            (httpx_probe, lambda: httpx_probe.normalize(hx)),
            (sherlock, lambda: sherlock.normalize(sh, username="alice")),
            (holehe, lambda: holehe.normalize(ho, email="analyst@example.org")),
            (archivebox, lambda: archivebox.normalize(ab)),
        )
        for module, make in cases:
            with self.subTest(adapter=module.MANIFEST.name):
                with mock.patch.object(module, "now_iso", return_value="2026-01-01T00:00:00+00:00"):
                    first = sdk.stable_hash(make())
                with mock.patch.object(module, "now_iso", return_value="2026-12-31T00:00:00+00:00"):
                    second = sdk.stable_hash(make())
                self.assertEqual(first, second)

    def test_two_collections_share_source_hashes(self):
        data = _json("ransomwatch", "posts.json")
        ctx = _ctx(ransomwatch.MANIFEST)
        ctx.get_json = lambda url, **kw: data  # type: ignore[method-assign]
        first = [e["source_hash"] for e in ransomwatch.Ransomwatch().collect(ctx)]
        # A second context simulates a later backfill of the same upstream index.
        ctx2 = _ctx(ransomwatch.MANIFEST)
        ctx2.get_json = lambda url, **kw: data  # type: ignore[method-assign]
        second = [e["source_hash"] for e in ransomwatch.Ransomwatch().collect(ctx2)]
        self.assertEqual(first, second)


# ---------------------------------------------------------------------------
# CLI parsing and collection
# ---------------------------------------------------------------------------

class ExiftoolTests(unittest.TestCase):
    def test_collect_emits_allowlisted_metadata_only(self):
        runner, calls = _fake_runner(_fixture("cli", "exiftool.json"))
        adapter = exiftool.Exiftool(["sample.pdf"], runner=runner, resolver=_found)
        envelopes = adapter.collect(_ctx(exiftool.MANIFEST))
        self.assertEqual(len(envelopes), 1)
        payload = envelopes[0]["payload"]
        self.assertEqual(payload["file_name"], "sample.pdf")
        self.assertEqual(payload["mime_type"], "application/pdf")
        self.assertEqual(payload["software"], "Fixture Writer 1.0")
        # Not allowlisted, must never be copied.
        self.assertNotIn("author", payload)
        self.assertNotIn("SourceFile", payload)
        self.assertIn("-json", calls[0]["argv"])

    def test_nonzero_exit_raises(self):
        runner, _ = _fake_runner("", returncode=1, stderr="bad file")
        adapter = exiftool.Exiftool(["sample.pdf"], runner=runner, resolver=_found)
        with self.assertRaises(sdk.AdapterError):
            list(adapter.collect(_ctx(exiftool.MANIFEST)))


class RipgrepTests(unittest.TestCase):
    def test_parse_ignores_non_match_events(self):
        matches = ripgrep.parse_rg_jsonl(_fixture("cli", "rg.jsonl"))
        self.assertEqual([m["path"] for m in matches], ["notes.txt", "sub/creds.txt"])
        self.assertEqual([m["line_number"] for m in matches], [3, 8])
        self.assertTrue(all(len(m["snippet"]) <= ripgrep.MAX_SNIPPET_CHARS for m in matches))

    def test_collect_emits_matches(self):
        runner, _ = _fake_runner(_fixture("cli", "rg.jsonl"))
        adapter = ripgrep.Ripgrep("password", ["."], runner=runner, resolver=_found)
        envelopes = adapter.collect(_ctx(ripgrep.MANIFEST))
        self.assertEqual(len(envelopes), 2)
        self.assertEqual(envelopes[0]["payload"]["kind"], "search_match")
        self.assertEqual(envelopes[0]["payload"]["pattern"], "password")

    def test_exit_one_is_an_empty_result(self):
        runner, _ = _fake_runner("", returncode=1)
        adapter = ripgrep.Ripgrep("absent", ["."], runner=runner, resolver=_found)
        self.assertEqual(adapter.collect(_ctx(ripgrep.MANIFEST)), [])

    def test_exit_two_is_a_real_failure(self):
        runner, _ = _fake_runner("", returncode=2, stderr="bad regex")
        adapter = ripgrep.Ripgrep("[", ["."], runner=runner, resolver=_found)
        with self.assertRaises(sdk.AdapterError):
            list(adapter.collect(_ctx(ripgrep.MANIFEST)))


class SubfinderTests(unittest.TestCase):
    def test_collect_uses_tor_and_dedupes_hosts(self):
        runner, calls = _fake_runner(_fixture("cli", "subfinder.jsonl"))
        adapter = subfinder.Subfinder("example.org", runner=runner, resolver=_found)
        envelopes = adapter.collect(_ctx(subfinder.MANIFEST))
        self.assertEqual(
            [e["payload"]["host"] for e in envelopes],
            ["www.example.org", "api.example.org", "dev.example.org"],
        )
        argv = calls[0]["argv"]
        self.assertIn("-proxy", argv)
        self.assertIn("socks5://127.0.0.1:9050", argv)
        self.assertEqual(calls[0]["kwargs"]["env"]["ALL_PROXY"], "socks5h://127.0.0.1:9050")


class HttpxTests(unittest.TestCase):
    def test_collect_normalises_and_dedupes_urls(self):
        runner, calls = _fake_runner(_fixture("cli", "httpx.jsonl"))
        adapter = httpx_probe.HttpxProbe(
            ["example.org", "https://example.org", "https://api.example.org:8443"],
            runner=runner,
            resolver=_found,
        )
        envelopes = adapter.collect(_ctx(httpx_probe.MANIFEST))
        self.assertEqual(
            [e["payload"]["url"] for e in envelopes],
            ["https://www.example.org/", "https://api.example.org:8443/"],
        )
        self.assertEqual(envelopes[0]["payload"]["tech"], ["nginx", "React"])
        self.assertIn("-proxy", calls[0]["argv"])

    def test_payload_extension_target_is_refused_before_running(self):
        runner, calls = _fake_runner("")
        adapter = httpx_probe.HttpxProbe(
            ["https://example.org/leak.zip"], runner=runner, resolver=_found
        )
        with self.assertRaises(sdk.PolicyDenied):
            list(adapter.collect(_ctx(httpx_probe.MANIFEST)))
        self.assertEqual(calls, [], "runner must not start for a forbidden target")

    def test_cleartext_target_is_refused_before_running(self):
        runner, calls = _fake_runner("")
        adapter = httpx_probe.HttpxProbe(
            ["http://example.org/"], runner=runner, resolver=_found
        )
        with _env(MERIDIAN_ALLOW_HTTP=None):
            with self.assertRaises(sdk.EgressError):
                list(adapter.collect(_ctx(httpx_probe.MANIFEST)))
        self.assertEqual(calls, [])


class SherlockTests(unittest.TestCase):
    def test_collect_parses_found_lines_only(self):
        runner, _ = _fake_runner(_fixture("cli", "sherlock.txt"))
        adapter = sherlock.Sherlock("alice", runner=runner, resolver=_found)
        envelopes = adapter.collect(_ctx(sherlock.MANIFEST))
        self.assertEqual(
            [e["payload"]["platform_slug"] for e in envelopes],
            ["github", "gitlab", "hackernews"],
        )
        self.assertEqual(envelopes[0]["payload"]["kind"], "account_presence")
        self.assertEqual(envelopes[0]["payload"]["profile_url"], "https://github.com/alice")


class HoleheTests(unittest.TestCase):
    def test_collect_parses_service_domains_only(self):
        runner, _ = _fake_runner(_fixture("cli", "holehe.txt"))
        adapter = holehe.Holehe("analyst@example.org", runner=runner, resolver=_found)
        envelopes = adapter.collect(_ctx(holehe.MANIFEST))
        self.assertEqual(
            [e["payload"]["service_domain"] for e in envelopes],
            ["adobe.com", "amazon.com", "github.com"],
        )
        self.assertNotIn("notused.example", [e["payload"]["service_domain"] for e in envelopes])


class ArchiveboxTests(unittest.TestCase):
    def test_list_only_emits_snapshot_metadata(self):
        runner, calls = _fake_runner(_fixture("cli", "archivebox.json"))
        adapter = archivebox.Archivebox(runner=runner, resolver=_found)
        envelopes = adapter.collect(_ctx(archivebox.MANIFEST))
        self.assertEqual(len(envelopes), 2)
        self.assertEqual(len(calls), 1, "no add call without URLs")
        payloads = [e["payload"] for e in envelopes]
        self.assertFalse(payloads[0]["oversized"])
        self.assertTrue(payloads[1]["oversized"])
        self.assertEqual(payloads[0]["tags"], ["reference", "demo"])
        self.assertEqual(envelopes[0]["observed_at"], payloads[0]["timestamp"])

    def test_urls_are_added_before_listing(self):
        runner, calls = _fake_runner(_fixture("cli", "archivebox.json"))
        adapter = archivebox.Archivebox(
            ["https://example.org"], runner=runner, resolver=_found
        )
        envelopes = adapter.collect(_ctx(archivebox.MANIFEST))
        self.assertEqual(len(envelopes), 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["argv"], ["archivebox", "add", "--depth=0", "https://example.org"])
        self.assertEqual(calls[1]["argv"], ["archivebox", "list", "--json"])
        self.assertIn("ALL_PROXY", calls[0]["kwargs"]["env"])

    def test_parse_accepts_jsonl_and_wrappers(self):
        rows = [
            {"url": "https://a.example/", "size": 10},
            {"url": "https://b.example/", "size": 20},
        ]
        jsonl = "\n".join(json.dumps(r) for r in rows)
        self.assertEqual(len(archivebox.parse_index(jsonl)), 2)
        self.assertEqual(len(archivebox.parse_index(json.dumps({"archives": rows}))), 2)
        self.assertEqual(len(archivebox.parse_index(json.dumps(rows))), 2)

    def test_add_requires_tor(self):
        runner, calls = _fake_runner("[]")
        adapter = archivebox.Archivebox(
            ["https://example.org"], runner=runner, resolver=_found
        )
        with _env(MERIDIAN_ALLOW_CLEARNET="1"):
            ctx = sdk.Context(archivebox.MANIFEST, egress_mode="direct")
            with self.assertRaises(sdk.EgressError):
                list(adapter.collect(ctx))
        self.assertEqual(calls, [])


# ---------------------------------------------------------------------------
# Missing binaries are blocked, never a crash
# ---------------------------------------------------------------------------

class BlockedBinaryTests(unittest.TestCase):
    def test_missing_binaries_reports_the_subset(self):
        resolver = lambda name: "/usr/bin/rg" if name == "rg" else None  # noqa: E731
        self.assertEqual(sdk.missing_binaries(("rg", "exiftool"), resolver=resolver), ("exiftool",))

    def test_require_binaries_raises_blocked_with_context(self):
        with self.assertRaises(sdk.BlockedError) as caught:
            sdk.require_binaries(("nope",), adapter="demo", resolver=lambda _: None)
        self.assertEqual(caught.exception.missing, ("nope",))
        payload = caught.exception.to_dict()
        self.assertEqual(payload["status"], "blocked")
        self.assertEqual(payload["adapter"], "demo")
        self.assertEqual(payload["missing"], ["nope"])

    def test_run_cli_missing_binary_is_blocked(self):
        with self.assertRaises(sdk.BlockedError):
            sdk.run_cli(["meridian-binary-that-does-not-exist-xyz"])

    def test_each_cli_adapter_blocks_when_its_binary_is_absent(self):
        for name, cls, args in CLI_ADAPTERS:
            with self.subTest(adapter=name):
                adapter = cls(*args, resolver=lambda _: None)
                with self.assertRaises(sdk.BlockedError) as caught:
                    list(adapter.collect(_ctx(cls.manifest)))
                self.assertIn(caught.exception.missing, (("exiftool",), ("rg",), ("subfinder",), ("httpx",), ("sherlock",), ("holehe",), ("archivebox",)))

    def test_run_adapter_returns_exit_3_and_structured_json(self):
        stderr = io.StringIO()
        argv = [
            "sample.pdf",
            "--env",
            "/nonexistent/meridian-test.env",
            "--json",
        ]
        with contextlib.redirect_stderr(stderr):
            code = sdk.run_adapter(
                lambda args: exiftool.Exiftool(
                    args.paths, resolver=lambda _: None
                ),
                argv,
                configure=lambda parser: parser.add_argument("paths", nargs="+"),
            )
        self.assertEqual(code, sdk.EXIT_BLOCKED)
        payload = json.loads(stderr.getvalue().strip())
        self.assertEqual(payload["status"], "blocked")
        self.assertEqual(payload["adapter"], "exiftool")
        self.assertEqual(payload["missing"], ["exiftool"])


# ---------------------------------------------------------------------------
# Kill switch
# ---------------------------------------------------------------------------

class KillSwitchTests(unittest.TestCase):
    def test_next_request_is_refused_within_one_second(self):
        ctx = _ctx(ransomwatch.MANIFEST)
        # A healthy request first, to model a run already in progress.
        self.assertEqual(
            ctx._guard("https://raw.githubusercontent.com/joshhighet/ransomwatch/main/posts.json"),
            "raw.githubusercontent.com",
        )
        os.environ["MERIDIAN_EGRESS_KILLSWITCH"] = "1"
        try:
            started = time.monotonic()
            with self.assertRaises(sdk.EgressError):
                ctx.request("https://raw.githubusercontent.com/joshhighet/ransomwatch/main/posts.json")
            elapsed = time.monotonic() - started
        finally:
            os.environ.pop("MERIDIAN_EGRESS_KILLSWITCH", None)
        self.assertLess(elapsed, 1.0, f"kill switch took {elapsed:.3f}s")
        self.assertIsNone(ctx._last_url, "no request may be recorded after the switch")


# ---------------------------------------------------------------------------
# CLI entrypoint / persistence seam
# ---------------------------------------------------------------------------

class RunAdapterTests(unittest.TestCase):
    ENV = "/nonexistent/meridian-test.env"

    def _run(self, argv):
        return sdk.run_adapter(_DummyAdapter(), [*argv, "--env", self.ENV])

    def test_dry_run_is_the_default(self):
        stdout = io.StringIO()
        with mock.patch.object(sdk, "persist_envelopes") as persist:
            with contextlib.redirect_stdout(stdout):
                code = self._run([])
        self.assertEqual(code, 0)
        persist.assert_not_called()
        self.assertIn("1 observation(s) from dummy_contract", stdout.getvalue())

    def test_json_output_is_a_list_without_persist(self):
        stdout = io.StringIO()
        with mock.patch.object(sdk, "persist_envelopes"):
            with contextlib.redirect_stdout(stdout):
                code = self._run(["--json"])
        self.assertEqual(code, 0)
        data = json.loads(stdout.getvalue())
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 1)

    def test_persist_calls_the_fabric_seam(self):
        stdout = io.StringIO()
        with mock.patch.object(
            sdk, "persist_envelopes", return_value=[{"deduplicated": False}]
        ) as persist:
            with contextlib.redirect_stdout(stdout):
                code = self._run(
                    ["--persist", "--workspace", "ws-test", "--actor", "tester", "--json"]
                )
        self.assertEqual(code, 0)
        persist.assert_called_once()
        _, kwargs = persist.call_args
        self.assertEqual(kwargs["workspace_slug"], "ws-test")
        self.assertEqual(kwargs["actor_label"], "tester")
        data = json.loads(stdout.getvalue())
        self.assertIn("envelopes", data)
        self.assertIn("persisted", data)

    def test_persist_failure_is_a_structured_error(self):
        stderr = io.StringIO()
        with mock.patch.object(sdk, "persist_envelopes", side_effect=RuntimeError("db down")):
            with contextlib.redirect_stderr(stderr):
                code = self._run(["--persist"])
        self.assertEqual(code, 2)
        payload = json.loads(stderr.getvalue().strip())
        self.assertEqual(payload["status"], "error")
        self.assertIn("persist failed", payload["error"])

    def test_adapter_factory_receives_parsed_namespace(self):
        seen = {}

        def factory(args):
            seen["limit"] = args.limit
            return _DummyAdapter()

        with mock.patch.object(sdk, "persist_envelopes"):
            code = sdk.run_adapter(factory, ["--limit", "3", "--env", self.ENV])
        self.assertEqual(code, 0)
        self.assertEqual(seen["limit"], 3)


# ---------------------------------------------------------------------------
# Proxy helpers
# ---------------------------------------------------------------------------

class ProxyTests(unittest.TestCase):
    def test_proxy_env_uses_dns_at_the_exit_node(self):
        ctx = _ctx(ransomwatch.MANIFEST)
        env = ctx.proxy_env(base={})
        for key in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
            self.assertEqual(env[key], "socks5h://127.0.0.1:9050")
        self.assertEqual(env["EGRESS_MODE"], "tor")

    def test_require_tor_refuses_direct_egress(self):
        with _env(MERIDIAN_ALLOW_CLEARNET="1"):
            ctx = sdk.Context(ransomwatch.MANIFEST, egress_mode="direct")
            with self.assertRaises(sdk.EgressError):
                ctx.require_tor()

    def test_require_tor_returns_the_socks_url(self):
        ctx = _ctx(subfinder.MANIFEST)
        self.assertEqual(ctx.require_tor(), "socks5h://127.0.0.1:9050")


# ---------------------------------------------------------------------------
# Registry reconciliation
# ---------------------------------------------------------------------------

class RegistryPhase2Tests(unittest.TestCase):
    def test_phase_2_adapters_are_ready_and_match_their_module(self):
        try:
            import yaml  # type: ignore
        except ImportError:
            self.skipTest("PyYAML not installed")
        reg = yaml.safe_load((ADAPTERS / "registry.yaml").read_text())
        entries = {e["name"]: e for e in reg["adapters"]}
        for module in NEW_ADAPTERS:
            name = module.MANIFEST.name
            with self.subTest(adapter=name):
                self.assertIn(name, entries, "adapter missing from registry")
                entry = entries[name]
                self.assertEqual(entry["status"], "ready")
                self.assertEqual(entry["module"], module.__name__)
                self.assertEqual(entry["taint_max"], module.MANIFEST.taint_max)
                self.assertEqual(entry["kind"], module.MANIFEST.kind)
                for binary in module.MANIFEST.requires:
                    self.assertIn(binary, entry.get("requires", []))


if __name__ == "__main__":
    unittest.main()
