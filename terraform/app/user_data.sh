#!/bin/bash
# First boot of the server (server.tf). Cloud-init runs this before the ECS agent starts, so
# the data disk is mounted before any container can write to /data.
set -euo pipefail

cat >> /etc/ecs/ecs.config <<EOF
ECS_CLUSTER=${cluster}
ECS_ENABLE_CONTAINER_METADATA=true
ECS_CONTAINER_STOP_TIMEOUT=30s
ECS_ENABLE_TASK_IAM_ROLE_NETWORK_HOST=true
EOF

# Containers run in the server's network (host mode). Only root (the ECS agent) may reach
# the metadata service and the server's credentials; every container runs as a non-root user
# (review S19). Tasks that need AWS get their own role from the agent's endpoint instead.
cat > /etc/systemd/system/block-imds.service <<'EOF'
[Unit]
Description=Only root may reach the instance metadata service
Before=docker.service ecs.service

[Service]
Type=oneshot
ExecStart=/usr/sbin/iptables -I OUTPUT -d 169.254.169.254 -m owner ! --uid-owner 0 -j REJECT
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
systemctl enable --now block-imds.service

# The data disk appears by its volume id once attached; format it only the first time.
DEVICE=/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_${volume_id}
for _ in $(seq 1 120); do
  [ -e "$DEVICE" ] && break
  sleep 5
done
if ! blkid "$DEVICE" >/dev/null 2>&1; then
  mkfs.xfs "$DEVICE"
fi
mkdir -p /data
echo "$DEVICE /data xfs defaults,nofail 0 2" >> /etc/fstab
mount /data

mkdir -p /data/postgres /data/caddy
chown 10002:10002 /data/caddy # the proxy's user (deploy/proxy/Dockerfile)
chown 70:70 /data/postgres # the postgres user in the Alpine image
chmod 700 /data/postgres
