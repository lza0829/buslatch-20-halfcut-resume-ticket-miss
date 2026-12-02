#!/bin/bash
# 后台起/停测试用 uvicorn，用 PID 文件避免自匹配。
set -u
PIDF=/tmp/blrun.pid
case "${1:-}" in
  stop)
    if [ -f "$PIDF" ]; then
      kill "$(cat "$PIDF")" 2>/dev/null || true
      rm -f "$PIDF"
      sleep 1
    fi
    ;;
  start)
    rm -rf /tmp/blrun
    cd /workspace
    env 数据目录=/tmp/blrun 预置目录=/workspace/fixtures PYTHONPATH=/workspace/backend \
      nohup /tmp/venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 12400 \
      > /tmp/blrun.log 2>&1 &
    echo $! > "$PIDF"
    for i in $(seq 1 40); do
      if curl -sf -m 1 http://127.0.0.1:12400/健康 >/dev/null; then echo "up"; exit 0; fi
      sleep 0.5
    done
    echo "failed to start"; tail -20 /tmp/blrun.log; exit 1
    ;;
  respawn)
    # 模拟进程崩溃后重启：库保留，进程换新。
    if [ -f "$PIDF" ]; then kill "$(cat "$PIDF")" 2>/dev/null || true; rm -f "$PIDF"; sleep 1; fi
    cd /workspace
    env 数据目录=/tmp/blrun 预置目录=/workspace/fixtures PYTHONPATH=/workspace/backend \
      nohup /tmp/venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 12400 \
      > /tmp/blrun-respawn.log 2>&1 &
    echo $! > "$PIDF"
    for i in $(seq 1 40); do
      if curl -sf -m 1 http://127.0.0.1:12400/健康 >/dev/null; then echo "up"; exit 0; fi
      sleep 0.5
    done
    echo "failed to start"; tail -20 /tmp/blrun-respawn.log; exit 1
    ;;
esac
