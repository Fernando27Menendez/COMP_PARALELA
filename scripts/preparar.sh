#!/usr/bin/env bash
# Deja el clúster listo para "kubectl apply -f k8s/": arranca Minikube y carga las imágenes.
set -euo pipefail
cd "$(dirname "$0")/.."

# --preload=false: no vuelve a descargar cientos de MB si el clúster ya existe
minikube status >/dev/null 2>&1 || minikube start --driver=docker --cpus=8 --memory=3500mb --preload=false

docker build -q -f docker/Dockerfile.master -t pcd-master:1.1 .
docker build -q -f docker/Dockerfile.worker -t pcd-worker:1.1 .
for imagen in redis:7.4-alpine openresty/openresty:1.31.9.1-alpine; do
  docker image inspect "$imagen" >/dev/null 2>&1 || docker pull -q "$imagen"
done
minikube image load pcd-master:1.1 pcd-worker:1.1 redis:7.4-alpine openresty/openresty:1.31.9.1-alpine
minikube image ls | grep -E 'pcd-|redis|openresty'
