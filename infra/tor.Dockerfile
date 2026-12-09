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

# Ensure a fresh named volume is owned by the tor user, then drop privileges.
ENTRYPOINT ["/bin/sh", "-c", "chown -R tor:tor /var/lib/tor && exec su-exec tor tor -f /etc/tor/torrc"]
