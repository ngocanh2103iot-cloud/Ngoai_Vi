#!/usr/bin/env bash
# Build đa kiến trúc và đẩy reader, logger, api, flasher lên Docker Hub dưới cùng một phiên bản.
# Dùng: ./scripts/release.sh 2.3
set -euo pipefail

ver="${1:-}"
if [[ $# -ne 1 || ! "$ver" =~ ^[0-9]+\.[0-9]+[0-9A-Za-z._-]*$ ]]; then
  echo "Dùng: $0 <phiên bản>, ví dụ: $0 2.3" >&2
  exit 2
fi
cd "$(dirname "$0")/.."

# --bootstrap: builder phải chạy thì mới liệt kê đủ kiến trúc
builder="$(docker buildx inspect --bootstrap)" || builder=""
for arch in arm64 arm/v7; do
  if [[ "$builder" != *linux/$arch* ]]; then
    cat >&2 <<MSG
Builder hiện tại không hỗ trợ linux/$arch. Cài bộ giả lập:
  docker run --privileged --rm tonistiigi/binfmt --install ${arch%/*}
rồi khởi động lại builder để nó nhận kiến trúc mới, và thử lại:
  docker buildx stop
Nếu chưa có builder kiểu docker-container thì tạo:
  docker buildx create --use --name multi
MSG
    exit 1
  fi
done

if ! info="$(docker info 2>/dev/null)" || [[ "$info" != *Username:* ]]; then
  echo "Chưa đăng nhập Docker Hub. Chạy: docker login" >&2
  exit 1
fi

TAG="$ver" docker buildx bake -f docker-compose.yml reader logger api flasher \
  --set '*.platform=linux/amd64,linux/arm64,linux/arm/v7' --push

cat <<MSG

Đã phát hành $ver. Trên từng thiết bị:
  1. sửa TAG=$ver trong .env
  2. docker compose pull
  3. docker compose up -d --no-build
MSG
