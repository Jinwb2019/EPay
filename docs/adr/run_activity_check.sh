#!/usr/bin/env bash
# Starts a throwaway Couchbase, runs activity_check.py against it, then removes it.
set -euo pipefail
cd "$(dirname "$0")"
NAME=activity-check-cb NET=activity-check-net
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
docker network create "$NET" >/dev/null
docker run -d --name "$NAME" --network "$NET" couchbase:community-8.0.1 >/dev/null

echo "Waiting for Couchbase to start..."
ready=no
for _ in $(seq 1 60); do
  if docker exec "$NAME" couchbase-cli cluster-init -c localhost --cluster-username Administrator --cluster-password password \
      --services data,index,query --cluster-ramsize 1024 --cluster-index-ramsize 256 >/dev/null 2>&1; then ready=yes; break; fi
  sleep 2
done
[ "$ready" = yes ] || { echo "Couchbase did not start. Last log lines:"; docker logs --tail 20 "$NAME"; exit 1; }
docker exec "$NAME" couchbase-cli bucket-create -c localhost -u Administrator -p password \
  --bucket activity --bucket-type couchbase --bucket-ramsize 512 \
  --storage-backend couchstore --bucket-replica 0 --wait

docker run --rm -i --network "$NET" -e CB_HOST="couchbase://$NAME" python:3.12 \
  sh -c "pip install -q --root-user-action=ignore couchbase==4.7.1 && python -u -" < activity_check.py
