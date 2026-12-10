# MERIDIAN — hardened, client-only Tor image for the lite profile.
#
# Built once with `make tor-up` (docker compose build). The container never
# relays or exits traffic; see infra/torrc.hardened for the guarantees.
FROM alpine:3.20

RUN apk add --no-cache tor su-exec netcat-openbsd \
 && mkdir -p /var/lib/tor \
 && chown -R tor:tor /var/lib/tor

COPY infra/torrc.hardened /etc/tor/torrc

EXPOSE 9050

# Ensure the named volume is owned by the tor user, then drop privileges.
#
# The volume persists across restarts and Tor chmods /var/lib/tor to 0700. On a
# later start the root entrypoint can stat the directory but cannot traverse it
# without CAP_DAC_OVERRIDE, which would make a blind `chown -R` fail. Only chown
# when ownership actually differs, and never abort startup if the recursive fix
# hits a stray path -- Tor will still correct its own permissions on launch.
ENTRYPOINT ["/bin/sh", "-c", "mkdir -p /var/lib/tor; want='tor:tor'; got=$(stat -c '%U:%G' /var/lib/tor 2>/dev/null || echo '?'); if [ \"$got\" != \"$want\" ]; then chown -R tor:tor /var/lib/tor 2>/dev/null || echo 'warning: could not chown /var/lib/tor; continuing' >&2; fi; exec su-exec tor tor -f /etc/tor/torrc"]
