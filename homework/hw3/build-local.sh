#!/bin/sh
# Run from repository root. Uses installed Go and Docker; no Go builder download.
set -eu
arch=$(docker info --format '{{.Architecture}}')
case "$arch" in aarch64|arm64) arch=arm64 ;; x86_64|amd64) arch=amd64 ;; *) exit 1 ;; esac
build_dir=$(mktemp -d)
trap 'rm -rf "$build_dir"' EXIT
for service in backend payment recommendations alertreceiver; do
  (cd "$service" && CGO_ENABLED=0 GOOS=linux GOARCH="$arch" go build -o "$build_dir/app" .)
  printf 'FROM scratch\nCOPY app /app\nENTRYPOINT ["/app"]\n' > "$build_dir/Dockerfile"
  docker build -t "sre-hw3-$service" "$build_dir"
done
