#!/usr/bin/env bash
# 把后端部署到树莓派 lrd-pi（经 Mac 跳板，文件用 base64 传），并重启 family-care 服务。
# RESET=1 ./deploy_pi.sh 会同时清空 ~/family-care/care.db（事件、规则、看护时长全部重来）。
set -euo pipefail
cd "$(dirname "$0")"
JUMP=${JUMP:-Mac-Tailscale}
PI=${PI:-pi@lrd-pi}
RESET=${RESET:-0}
PIOPT="-o ConnectTimeout=10 -o UserKnownHostsFile=/tmp/pi_kh -o StrictHostKeyChecking=accept-new"
payload=$(tar czf - server.py seed.json family-care.service | base64 -w0)
ssh -o ConnectTimeout=10 "$JUMP" "ssh $PIOPT $PI 'mkdir -p ~/family-care && cd ~/family-care && base64 -d | tar xzf - && \
  python3 -c \"import ast,sys; ast.parse(open(\\\"server.py\\\").read())\" && \
  sudo install -m 644 family-care.service /etc/systemd/system/family-care.service && \
  sudo systemctl daemon-reload && sudo systemctl stop family-care; \
  if [ $RESET = 1 ]; then rm -f care.db care.db-wal care.db-shm; echo 数据库已清空; fi; \
  sudo systemctl enable family-care && sudo systemctl start family-care && \
  sleep 3 && systemctl is-active family-care && curl -s -m 5 http://127.0.0.1:8100/healthz'" <<<"$payload"
