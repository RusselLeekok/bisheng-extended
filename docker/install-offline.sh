#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ "$#" -gt 0 ]; then
  IMAGE_ARCHIVES=("$@")
else
  IMAGE_ARCHIVES=(
    "images/lingrong-app-images.tar"
    "images/lingrong-all-images.tar"
    "images/bisheng-all-images.tar"
  )
fi

LOADED_IMAGE=0
for image_archive in "${IMAGE_ARCHIVES[@]}"; do
  if [ -f "$image_archive" ]; then
    echo "Loading images from $image_archive"
    docker load -i "$image_archive"
    LOADED_IMAGE=1
  fi
done

if [ "$LOADED_IMAGE" -eq 0 ]; then
  echo "No image archive found. Skip docker load and try to use local or registry images."
fi

mkdir -p data/lingrong data/es data/milvus data/milvus-etcd data/milvus-minio data/redis mysql/data

docker compose --env-file .env \
  -f docker-compose.yml \
  -f docker-compose.deploy.yml \
  -p lingrong up -d

docker compose --env-file .env \
  -f docker-compose.yml \
  -f docker-compose.deploy.yml \
  -p lingrong ps
