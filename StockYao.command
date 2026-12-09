#!/bin/bash
# Finder: double-click, or put a Finder alias of this file on the desktop.
set -uo pipefail
export PATH="$HOME/.docker/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"
TASK_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$TASK_ROOT" || exit 1
NO_OPEN=0
CHECK_ONLY=0
for arg in "$@"; do
  case "$arg" in --no-open) NO_OPEN=1;; --check) CHECK_ONLY=1;; *) echo "Usage: $0 [--no-open] [--check]"; exit 2;; esac
done
finish_error() {
  echo
  echo "啟動未完成：$1"
  echo "設定連接埠：編輯本專案 .env 的 FRONTEND_PORT（預設5173）、API_PORT（預設8000）。"
  echo "更改後重新執行本檔；不會自動搶占、關閉其他程式或偷偷換埠。"
  echo "固定網址的桌面／手機捷徑若換埠需更新一次；本啟動器會讀取實際網址。"
  if [ -t 0 ] && [ "$NO_OPEN" = 0 ]; then read -r -p "按 Enter 關閉…" _; fi
  exit 1
}
command -v docker >/dev/null 2>&1 || finish_error "找不到 Docker CLI，請先安裝 Docker Desktop。"
if ! docker info >/dev/null 2>&1; then
  if [ "$(uname)" = Darwin ] && [ "$CHECK_ONLY" = 0 ]; then
    echo "正在啟動 Docker Desktop…"
    open -a Docker || finish_error "無法開啟 Docker Desktop。"
    for ((i=0;i<45;i++)); do docker info >/dev/null 2>&1 && break; sleep 2; done
  fi
  docker info >/dev/null 2>&1 || finish_error "Docker 引擎尚未就緒。"
fi
[ -f .env ] || { [ "$CHECK_ONLY" = 0 ] && cp .env.example .env; }
echo "Stock Yao Scout V0.50 · $TASK_ROOT"
if [ "$CHECK_ONLY" = 0 ]; then
  echo "檢查與建置程式，再啟動服務（已快取的步驟會重用）…"
  if ! docker compose up --build -d; then
    echo "若上方出現 address already in use / port is already allocated，表示固定埠被占用。"
    echo "目前常用埠的監聽者（僅診斷，不關閉）："
    lsof -nP -iTCP:5173 -iTCP:8000 -sTCP:LISTEN 2>/dev/null || true
    docker compose ps
    finish_error "請依上方錯誤排查；可停止您確認不用的其他服務，或在.env明確指定另一個埠。"
  fi
fi
ACTUAL_BINDING="$(docker compose port frontend 5173 2>/dev/null)" || finish_error "前端未運作，請先執行本檔啟動。"
ACTUAL_PORT="${ACTUAL_BINDING##*:}"
[[ "$ACTUAL_PORT" =~ ^[0-9]+$ ]] || finish_error "無法讀取前端映射埠。"
APP_URL="http://localhost:${ACTUAL_PORT}/"
echo
echo "App 實際網址：$APP_URL"
echo "服務與連接埠："
docker compose ps
READY=0
for ((i=0;i<30;i++)); do
  if curl --fail --silent --max-time 2 "$APP_URL" >/dev/null; then READY=1; break; fi
  [ "$CHECK_ONLY" = 1 ] && break
  sleep 2
done
[ "$READY" = 1 ] || finish_error "前端網址尚未可用；請查看 docker compose logs --tail=80。"
if [ "$NO_OPEN" = 0 ] && [ "$(uname)" = Darwin ]; then open "$APP_URL"; fi
echo "已就緒。平常停止：docker compose stop；本機固定網址未改埠就不變。"
