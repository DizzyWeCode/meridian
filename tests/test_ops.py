"""MERIDIAN operations tests.

These tests guard the operational artifacts that make the platform survivable:
encrypted backups, a restore path, systemd units, a host egress allowlist, and an
incident runbook. They are static: no network, no root, no running stack.

Run:
    python3 -m unittest tests.test_ops -v
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
SYSTEMD = ROOT / "infra" / "systemd"
SYSTEMD_ROOT = ROOT / "infra" / "systemd-root"
NFT = ROOT / "infra" / "nftables" / "meridian-egress.nft"
RUNBOOK = ROOT / "docs" / "runbooks" / "suspected-host-compromise.md"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class GitignoreTests(unittest.TestCase):
    """A secret or evidence directory that is committable is a breach waiting to happen."""

    def setUp(self) -> None:
        self.text = read(ROOT / ".gitignore")
        self.patterns = {
            line.strip()
            for line in self.text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        }

    def test_secrets_ignored(self) -> None:
        for pat in (".env", "secrets/", "*.key", "*.pem"):
            self.assertIn(pat, self.patterns, f"{pat!r} must be ignored")

    def test_env_example_allowed(self) -> None:
        self.assertIn("!.env.example", self.patterns)

    def test_runtime_data_ignored(self) -> None:
        for pat in ("data/*", "backups/", "*.dump", "*.db"):
            self.assertIn(pat, self.patterns, f"{pat!r} must be ignored")

    def test_caches_and_volumes_ignored(self) -> None:
        for pat in ("__pycache__/", "node_modules/", ".next/", "postgres-data/"):
            self.assertIn(pat, self.patterns)

    def test_key_files_not_negated(self) -> None:
        # Only .env.example may be un-ignored; never keys or dumps.
        negations = sorted(p for p in self.patterns if p.startswith("!"))
        self.assertEqual(negations, ["!.env.example", "!data/.gitkeep"])


class BackupScriptTests(unittest.TestCase):
    """Backups are only useful if they are encrypted, verified, and not beside the key."""

    def setUp(self) -> None:
        self.script = read(SCRIPTS / "backup.sh")

    def test_strict_mode(self) -> None:
        self.assertIn("set -Eeuo pipefail", self.script)

    def test_uses_restic(self) -> None:
        self.assertIn("restic backup", self.script)
        self.assertIn("restic check", self.script)

    def test_uses_password_file_not_inline_password(self) -> None:
        self.assertIn("RESTIC_PASSWORD_FILE", self.script)
        self.assertNotRegex(
            self.script, r"RESTIC_PASSWORD=[^\s]", "must not inline the repository password"
        )

    def test_password_file_permissions_enforced(self) -> None:
        self.assertIn("stat -c '%a'", self.script)
        self.assertIn("0600", self.script)

    def test_refuses_password_beside_repository(self) -> None:
        self.assertIn("password file sits beside the repository", self.script)

    def test_dumps_database_and_stages_env(self) -> None:
        self.assertIn("pg_dump", self.script)
        self.assertIn("env.bak", self.script)

    def test_manifest_and_retention(self) -> None:
        self.assertIn("manifest-", self.script)
        self.assertIn("restic forget", self.script)

    def test_no_plaintext_dump_left_in_repo(self) -> None:
        # The dump is staged in mktemp and removed on exit.
        self.assertIn("mktemp", self.script)
        self.assertIn("trap cleanup EXIT", self.script)


class RestoreTests(unittest.TestCase):
    def test_restore_drill_verifies_structure(self) -> None:
        script = read(SCRIPTS / "restore_drill.sh")
        self.assertIn("pg_restore --list", script)
        self.assertIn("TABLE DATA", script)
        self.assertIn("meridian_restore_drill", script)

    def test_restore_live_is_destructive_and_guarded(self) -> None:
        script = read(SCRIPTS / "restore_live.sh")
        self.assertIn('CONFIRM', script)
        self.assertIn("pre-restore", script)
        self.assertIn("--clean --if-exists", script)


class SystemdUnitTests(unittest.TestCase):
    """Units must render with substituted paths and parse without errors."""

    REQUIRED = {
        "meridian.target",
        "meridian-stack.service",
        "meridian-tor.service",
        "meridian-api.service",
        "meridian-web.service",
        "meridian-backup.service",
        "meridian-backup.timer",
        "meridian-anoncheck.service",
        "meridian-anoncheck.timer",
    }

    def test_all_units_present(self) -> None:
        present = {p.name for p in SYSTEMD.iterdir()}
        self.assertTrue(self.REQUIRED <= present, self.REQUIRED - present)

    def test_templates_have_no_unresolved_placeholders_after_render(self) -> None:
        for unit in SYSTEMD.iterdir():
            raw = read(unit)
            rendered = raw.replace("@MERIDIAN_ROOT@", "/srv/meridian").replace(
                "@ENV_FILE@", "/srv/meridian/.env"
            )
            if unit.suffix in {".service", ".target", ".timer"}:
                self.assertNotIn("@MERIDIAN_ROOT@", rendered, unit.name)
                self.assertNotIn("@ENV_FILE@", rendered, unit.name)

    def test_installer_lists_every_unit(self) -> None:
        installer = read(SCRIPTS / "install_systemd.sh")
        for name in self.REQUIRED:
            self.assertIn(name, installer, f"installer does not install {name}")

    @unittest.skipUnless(shutil.which("systemd-analyze"), "systemd-analyze not installed")
    def test_units_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for unit in SYSTEMD.iterdir():
                rendered = read(unit).replace("@MERIDIAN_ROOT@", str(ROOT)).replace(
                    "@ENV_FILE@", str(ROOT / ".env")
                )
                (tmp_path / unit.name).write_text(rendered, encoding="utf-8")
            files = [str(p) for p in tmp_path.iterdir()]
            proc = subprocess.run(
                ["systemd-analyze", "verify", "--user", *files],
                capture_output=True,
                text=True,
            )
            # Missing application binaries (api/web not built yet) are expected;
            # syntax/parse errors naming a meridian unit are not.
            bad = [
                line
                for line in (proc.stderr + proc.stdout).splitlines()
                if "meridian-" in line
                and re.search(r"Unknown key|Invalid|Failed to parse|not a valid", line)
                and "not executable" not in line
            ]
            self.assertEqual(bad, [], "\n".join(bad))


class EgressPersistenceTests(unittest.TestCase):
    """A manually applied allowlist is gone after reboot. Persist it or it is theatre."""

    def setUp(self) -> None:
        self.unit = SYSTEMD_ROOT / "meridian-egress.service"
        self.installer = read(SCRIPTS / "install_egress_unit.sh")
        self.text = read(self.unit)

    def test_root_unit_exists(self) -> None:
        self.assertTrue(self.unit.is_file())

    def test_unit_is_oneshot_and_stays_active(self) -> None:
        self.assertIn("Type=oneshot", self.text)
        self.assertIn("RemainAfterExit=yes", self.text)

    def test_applies_before_docker(self) -> None:
        self.assertIn("Before=docker.service", self.text)

    def test_validates_then_applies_ruleset(self) -> None:
        self.assertIn("ExecStartPre=@NFT@ -c -f", self.text)
        self.assertIn("ExecStart=@NFT@ -f", self.text)
        self.assertIn("meridian-egress.nft", self.text)

    def test_stop_removes_table(self) -> None:
        self.assertRegex(self.text, r"ExecStop=@NFT@ delete table inet meridian_egress")

    def test_unit_has_no_unresolved_placeholders_after_render(self) -> None:
        rendered = self.text.replace("@MERIDIAN_ROOT@", "/srv/meridian").replace(
            "@NFT@", "/usr/sbin/nft"
        )
        self.assertNotIn("@MERIDIAN_ROOT@", rendered)
        self.assertNotIn("@NFT@", rendered)

    def test_installer_requires_root(self) -> None:
        self.assertIn("id -u", self.installer)

    def test_installer_validates_and_enables(self) -> None:
        self.assertIn('"$NFT" -c -f "$RULESET"', self.installer)
        self.assertIn("systemctl enable", self.installer)
        self.assertIn("/etc/systemd/system", self.installer)

    def test_installer_supports_uninstall(self) -> None:
        self.assertIn("--uninstall", self.installer)
        self.assertIn('rm -f "$UNIT_DIR/$UNIT_NAME"', self.installer)

    def test_incident_check_does_not_false_fail_without_root(self) -> None:
        # `nft list` needs root; an unprivileged sweep must not call that "insecure".
        text = read(SCRIPTS / "incident_check.sh")
        self.assertIn("sudo -n nft list table inet meridian_egress", text)
        self.assertIn("systemctl is-active meridian-egress.service", text)
        self.assertIn('"$nft_loaded" == "no"', text)
        self.assertIn("cannot read the ruleset without root", text)


class NftablesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = read(NFT)

    def test_output_policy_is_drop(self) -> None:
        self.assertRegex(self.text, r"hook output[^\n]*policy drop")

    def test_loopback_and_established_allowed(self) -> None:
        self.assertIn('oifname "lo" accept', self.text)
        self.assertIn("ct state established,related accept", self.text)

    def test_docker_bridges_allowed(self) -> None:
        self.assertIn("172.16.0.0/12 accept", self.text)

    def test_forward_left_to_docker(self) -> None:
        self.assertRegex(self.text, r"hook forward[^\n]*policy accept")

    def test_ruleset_replaces_existing_table(self) -> None:
        self.assertIn("destroy table inet meridian_egress", self.text)

    def test_apply_verify_rollback_exist_and_root_gate(self) -> None:
        for name in ("nft_apply.sh", "nft_verify.sh", "nft_rollback.sh"):
            script = read(SCRIPTS / name)
            self.assertIn('id -u', script, f"{name} must require root")
        verify = read(SCRIPTS / "nft_verify.sh")
        self.assertIn("policy drop", verify)
        self.assertIn("IsTor", verify)


class RunbookTests(unittest.TestCase):
    def test_runbook_exists(self) -> None:
        self.assertTrue(RUNBOOK.is_file())

    def test_runbook_covers_the_sequence(self) -> None:
        text = read(RUNBOOK).lower()
        for phase in ("preserve", "contain", "rotate", "rebuild", "verify", "restore"):
            self.assertIn(phase, text, f"runbook omits {phase}")

    def test_runbook_warns_about_deanonymization(self) -> None:
        text = read(RUNBOOK).lower()
        self.assertIn("de-anonym", text.replace("de-anonymized", "de-anonym"))

    def test_runbooks_index_links_compromise_runbook(self) -> None:
        index = read(ROOT / "docs" / "runbooks" / "README.md")
        self.assertIn("suspected-host-compromise.md", index)


class ScriptHygieneTests(unittest.TestCase):
    """Every shipped shell script must be executable and parse cleanly."""

    def test_scripts_executable(self) -> None:
        for script in SCRIPTS.glob("*.sh"):
            mode = script.stat().st_mode
            self.assertTrue(mode & stat.S_IXUSR, f"{script.name} is not executable")

    def test_scripts_parse(self) -> None:
        for script in SCRIPTS.glob("*.sh"):
            proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"{script.name}: {proc.stderr}")

    def test_incident_check_reports_and_exits_nonzero_on_failure(self) -> None:
        text = read(SCRIPTS / "incident_check.sh")
        self.assertIn("exit 1", text)
        self.assertIn(".env is not tracked", text)
        self.assertIn("anon_check.py", text)


class MakefileTargetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = read(ROOT / "Makefile")

    def test_ops_targets_exist(self) -> None:
        for target in (
            "backup-init",
            "backup",
            "backup-check",
            "restore-drill",
            "restore-drill-db",
            "restore",
            "systemd-install",
            "systemd-enable",
            "systemd-uninstall",
            "systemd-status",
            "nft-apply",
            "nft-verify",
            "nft-rollback",
            "nft-install",
            "nft-uninstall",
            "incident-check",
        ):
            self.assertRegex(
                self.text, rf"(?m)^{re.escape(target)}:", f"missing target {target}"
            )

    def test_test_target_still_runs_suites(self) -> None:
        self.assertIn("unittest discover -s tests", self.text)
        self.assertIn("anon_check.py --no-net", self.text)


if __name__ == "__main__":
    unittest.main()
