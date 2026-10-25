# The nightly backup's image (TECH_SPEC D86): pg_dump and the AWS CLI, nothing else. Built and
# pushed with the api and proxy images (deploy/deploy.sh). Postgres 18's client, which dumps
# a 17 server as well. The base is pinned by digest; Dependabot bumps it (review S25).
FROM postgres:18.6-trixie@sha256:edb0c08dc33befd0262ab3b5cf1c4f3f8cfd8b09e88c05b45adee29d6761ddb6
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
