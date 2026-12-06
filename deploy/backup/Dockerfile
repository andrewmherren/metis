# The nightly backup's image (TECH_SPEC D86): pg_dump and the AWS CLI, nothing else. Built and
# pushed with the api and proxy images (deploy/deploy.sh). Postgres 18's client, which dumps
# a 17 server as well. The base is pinned by digest; Dependabot bumps it (review S25).
FROM postgres:18.6-trixie@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42
# Debian's own packages only: the image's PostgreSQL apt repository isn't needed for this.
RUN rm -f /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends awscli \
    && rm -rf /var/lib/apt/lists/*
COPY backup.sh /usr/local/bin/backup
# Not root, like every container on the server (review S19): its role comes from the ECS
# agent, not the metadata service.
USER postgres
ENTRYPOINT ["backup"]
