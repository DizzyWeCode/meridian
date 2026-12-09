# Runbook — suspected host compromise

**Use this when** you believe the machine running MERIDIAN has been compromised, or
when `make anon-check` starts failing, or when you see unexpected egress, listeners,
logins, or container activity.

The objective is not "clean it fast." It is: **preserve evidence, contain, then
rebuild from known-good.** MERIDIAN holds investigative identities, source
relationships, and (potentially) material that could harm third parties. Treat a
compromise as both a data-loss event and a **de-anonymization event**.

> Threat model reminder: MERIDIAN's anonymity guarantees assume the host is
> trustworthy. A compromised host can exfiltrate your Tor exit traffic metadata,
> your case data, and your source list. See `docs/05-anonymity.md` §2 and §5.

---

## 0. Decide: is this real?

Trigger the runbook on any of:

- `make anon-check` fails, or reports `IsTor: false`.
- Direct clearnet egress succeeds while the nftables allowlist is loaded.
- An unknown process is listening on a non-loopback interface.
- An unknown user, SSH key, cron job, systemd unit, or container appears.
- Unexpected outbound volume or connections to non-Tor destinations.
- A source, feed, or DLS reports contact from an identity you did not use.
- Files appear under `data/` that no play or adapter produced.
- The machine prompts for credentials you did not initiate.

If you are unsure, still do **§1 (preserve) and §2 (stop the bleeding)**. Preservation
is cheap; reconstruction later is not.

---

## 1. Preserve evidence first (before you reboot or reinstall)

Do **not** power off, do not `docker system prune`, do not delete "weird" files.
Volatile state vanishes on reboot.

```bash
mkdir -p ~/meridian-incident/$(date -u +%Y%m%dT%H%M%SZ)/{live,logs,backups,notes}
IR=~/meridian-incident/<stamp>
```

Capture, in this order (most volatile first):

1. **Who is on the box**
   ```bash
   who -a; w; last -a | head -50; lastb -a | head -50
   ss -tunap > "$IR/live/netstat.txt"
   ps -eo pid,ppid,user,lstart,cmd --forest > "$IR/live/ps.txt"
   ```
2. **Kernel and boot state**
   ```bash
   uname -a > "$IR/live/uname.txt"; uptime >> "$IR/live/uname.txt"
   dmesg > "$IR/live/dmesg.txt" 2>/dev/null || true
   lsmod > "$IR/live/lsmod.txt"
   ```
3. **Persistence surface**
   ```bash
   crontab -l > "$IR/live/crontab.txt" 2>&1 || true
   ls -la /etc/cron.* /etc/cron.d > "$IR/live/cron-dirs.txt" 2>&1 || true
   systemctl --user list-units --all > "$IR/live/systemd-user.txt" 2>&1 || true
   systemctl list-units --all > "$IR/live/systemd-system.txt" 2>&1 || true
   cp -a ~/.ssh "$IR/live/ssh" 2>/dev/null || true
   cp -a ~/.config/systemd/user "$IR/live/systemd-units" 2>/dev/null || true
   ```
4. **Containers and images**
   ```bash
   docker ps -a > "$IR/live/docker-ps.txt"
   docker images --digests > "$IR/live/docker-images.txt"
   docker network ls > "$IR/live/docker-networks.txt"
   docker inspect "$(docker ps -aq)" > "$IR/live/docker-inspect.json" 2>/dev/null || true
   ```
5. **MERIDIAN runtime state (read-only snapshot)**
   ```bash
   docker compose -f infra/docker-compose.lite.yml --env-file .env logs --no-color > "$IR/logs/compose.log" 2>&1 || true
   journalctl --user -u 'meridian-*' --no-pager > "$IR/logs/journal-user.txt" 2>&1 || true
   cp -a data "$IR/data-snapshot" 2>/dev/null || true   # includes CAS; can be large
   ```
6. **Firewall and routing**
   ```bash
   sudo nft list ruleset > "$IR/live/nft-ruleset.txt" 2>&1 || true
   ip addr > "$IR/live/ip-addr.txt"; ip route > "$IR/live/ip-route.txt"
   ```
7. **Hashes, so the evidence can be shown unaltered later**
   ```bash
   ( cd "$IR" && find . -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS )
   sha256sum "$IR/SHA256SUMS" | tee "$IR/SHA256SUMS.sha256"
   ```

If you can afford it, take a **full disk image** before remediation
(`dd`/`dcfldd` to an external disk, verified by hash). Do not write the image back
to the suspect disk.

> **You are now likely de-anonymized.** Assume every source contact made from this
> machine may be attributable. Do not reconnect to sensitive sources from it.

---

## 2. Stop the bleeding (contain)

Containment choices trade evidence integrity for safety. Prefer *isolation* over
*deletion*.

- **Cut egress, keep the host alive for forensics.** Remove the allowlist only if
  it is actively interfering with diagnosis; otherwise it already blocks host
  clearnet egress by design:
  ```bash
  sudo scripts/nft_rollback.sh    # NOTE: re-opens clearnet; only if needed to investigate
  ```
- **Stop MERIDIAN, do not destroy it:**
  ```bash
  systemctl --user stop meridian.target meridian-backup.timer meridian-anoncheck.timer
  docker compose -f infra/docker-compose.lite.yml --env-file .env stop
  ```
  Do **not** run `down -v`; that deletes the database and Tor state you need as evidence.
- **Revoke credentials that could be in flight** (see §3). Rotation, not just deletion.
- **Isolate the network** at the switch/hypervisor if you have that control.
- **Do not trust the machine** to tell you it is clean. Rootkits defeat local
  inspection. Plan a rebuild.

---

## 3. Rotate everything the host could have seen

Order matters: rotate the *outermost* secrets first so a stolen inner secret cannot
re-derive access.

1. **Restic password / repository.** If the host held the password file, an attacker
   can read every backup. Create a **new repository**, re-back up from a trusted
   source, and retire the old one:
   ```bash
   FORCE=1 scripts/backup_init.sh          # new password, new repo if path changed
   ```
   If the old repo may be read by an attacker, treat its contents as disclosed.
2. **`.env` secrets.** Every value in `.env`:
   - `MERIDIAN_SECRET` (session signing)
   - `POSTGRES_PASSWORD` (and `ALTER USER` in the DB)
   - `MEILI_MASTER_KEY`
   - any adapter API keys / `AGE_RECIPIENT` escrow keys
   Regenerate with `openssl rand`, then `chmod 600 .env`.
3. **Tor identity.** Delete Tor's state so a new guard/circuit set is chosen:
   ```bash
   docker compose -f infra/docker-compose.lite.yml --env-file .env --profile tor down
   # remove the tor-data volume explicitly, then: make tor-up
   ```
4. **Host credentials.** SSH keys, GPG keys, browser sessions, password-manager
   sessions, cloud tokens, git credentials, and any account the host was logged into.
   Revoke sessions server-side, not just locally.
5. **Investigative identities.** Any sock puppet, email alias, or account used from
   this host is burned. Do not reuse it. Record which sources it touched.
6. **Notify.** If third-party data or source safety is implicated, follow your legal
   and ethical obligations (`docs/04-delivery-plan.md` §governance).

Never restore an old `.env` or backup password "just to get running." That
re-introduces the compromised secret.

---

## 4. Verify the anonymity path before trusting it again

After rebuilding or before resuming work on a *clean* host:

```bash
make tor-up
make anon-check           # must end with IsTor=true and all hard checks PASS
make incident-check       # must exit 0
sudo make nft-apply       # only after images are pulled
sudo make nft-verify      # direct egress blocked; Tor egress works
```

Do not resume source collection until `anon-check` and `nft-verify` both pass on the
rebuilt host. A single direct fetch can burn a source.

---

## 5. Recover data — from a verified snapshot, into a clean host

Only restore into a **rebuilt, verified** host. Restoring into the suspect host
re-infects your data.

```bash
make restore-drill-db     # prove the snapshot is readable and complete
CONFIRM=restore SNAPSHOT=latest scripts/restore_live.sh latest
```

Then re-run the boundary tests and the anonymity audit:

```bash
make test
make anon-check
make incident-check
```

---

## 6. Post-incident

- Write a **timeline** from the §1 evidence (first suspicious event → containment).
- Identify the **entry vector** (stolen key, exposed service, malicious dependency,
  physical access, phishing the operator).
- Add a **detection** that would have caught it earlier (unexpected listener, egress
  to a non-Tor destination, new systemd unit, container drift). Wire it into
  `incident-check` or the systemd timers.
- If the compromise touched sources or third parties, disclose per your obligations.
- Update this runbook with what you learned.

---

## Quick reference

| Symptom | First action |
|---|---|
| `anon-check` fails / `IsTor:false` | Stop adapters; `make tor-up`; re-run; assume de-anonymized until proven clean |
| Direct egress works with allowlist loaded | `sudo nft list ruleset`; check for a conflicting table; treat as compromised |
| Unknown listener | `ss -tunap`; capture; do not kill yet |
| Unexpected container / image | `docker ps -a`, `docker images --digests`; capture; `make down` (not `-v`) |
| Backup unreachable | Do not proceed with destructive work; restore from an off-site copy |
| Suspected rootkit | Image the disk; rebuild; do not trust local scanning |

**Golden rule:** preserve → contain → rotate → rebuild → verify → restore.
Never the other order.
