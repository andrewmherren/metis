# Caddy with this app's config (deploy/proxy/Caddyfile). Its certificates live in /data,
# a folder on the server's data disk, so a restart doesn't ask Let's Encrypt again.
FROM caddy:2.10.2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
