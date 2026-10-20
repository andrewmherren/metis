# Caddy with this app's config (deploy/proxy/Caddyfile) and the Route 53 DNS module, so it
# proves the origin's name to Let's Encrypt through DNS and no port 80 is needed (review S23).
# Base images are pinned by digest; Dependabot bumps them (review S25).
# The build stage runs on the builder's own platform and cross-compiles for the server's: Go
# compiled under arm64 emulation took over half an hour in CI.
FROM --platform=$BUILDPLATFORM caddy:2.11.7-builder@sha256:d842facfd63b960922e57444ff76fd8f0793a66dfdcf481af8026e1f4e6a39b4 AS build
ARG TARGETOS TARGETARCH
RUN GOOS=$TARGETOS GOARCH=$TARGETARCH xcaddy build --with github.com/caddy-dns/route53@v1.6.2

FROM caddy:2.11.7-alpine@sha256:d8542f48d34a9cf4e4c11a478865229840e87e4c96ea3f439101f31a5d35f75f
# The pinned base doesn't get Alpine's security fixes until Dependabot bumps it: take them
# at build time, so each deploy ships whatever has been fixed (S25).
RUN apk upgrade --no-cache
COPY --from=build /usr/bin/caddy /usr/bin/caddy
COPY Caddyfile /etc/caddy/Caddyfile
# Not root: it listens on 8443, so it needs no privilege at all, and the server's firewall
# rule keeps every non-root user from the metadata service and its credentials (S19).
# Certificates and Caddy's own state live in /data, on the server's data disk.
ENV XDG_DATA_HOME=/data \
    XDG_CONFIG_HOME=/data/config
USER 10002:10002
