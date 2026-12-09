# Runbooks

Operational procedures for when something is wrong. Each runbook is written to be
followed under stress: numbered steps, exact commands, and an explicit "do not do
this" list.

| Runbook | Use when |
|---|---|
| [Suspected host compromise](suspected-host-compromise.md) | You suspect the machine running MERIDIAN is compromised, or `make anon-check` starts failing, or you see unexpected egress/listeners/logins. |

Related operational docs:

- [Anonymity model](../05-anonymity.md) — what the platform guarantees and what it does not.
- [Delivery plan §4](../04-delivery-plan.md) — operations, backups, and governance.

## Routine operations (not incidents)

| Task | Command |
|---|---|
| First-time backup setup | `make backup-init` |
| Nightly encrypted backup | `make backup` (or the `meridian-backup.timer`) |
| Verify backups | `make backup-check` |
| Rehearse a restore | `make restore-drill-db` |
| Anonymity audit | `make anon-check` |
| Post-incident sweep | `make incident-check` |
| Install systemd user units | `make systemd-enable` |
| Host egress allowlist | `sudo make nft-apply` then `sudo make nft-verify` |
