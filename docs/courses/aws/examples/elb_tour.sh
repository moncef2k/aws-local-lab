#!/usr/bin/env bash
# A tour of the lab's load balancer (the stand-in of an ALB). Run it from the project folder, with the lab up.
# Change U if your load balancer is not on port 8088. Step 5 stops the container aws-local-lab-api-2 for a few seconds.
U=http://127.0.0.1:8088

spread() {  # spread N: N requests to /whoami, then how many each replica answered
  for i in $(seq 1 "$1"); do curl -s -m 5 $U/whoami; echo; done \
    | sed -n 's/.*"hostname":"\([0-9a-f]*\)".*/\1/p' | sort | uniq -c | sed 's/^ */    /'
}

echo "== 1. one entry point, three targets: 30 requests to /whoami"
spread 30

echo "== 2. rules on the HOST NAME (same door, same port, different Host header)"
for pair in "localhost /health" "grafana.localhost /api/health" "prometheus.localhost /-/healthy" "s3.localhost /"; do
  set -- $pair
  code=$(curl -s -o /dev/null -w '%{http_code}' -H "Host: $1" $U$2)
  body=$(curl -s -H "Host: $1" $U$2 | tr -d '\n' | cut -c1-48)
  printf '  Host: %-20s GET %-13s -> HTTP %s  %s\n' "$1" "$2" "$code" "$body"
done

echo "== 3. rules on the PATH (host: localhost)"
for p in / /assets/app.540efee7.js /health /notes/999999; do
  printf '  GET %-24s -> HTTP %s, %s\n' $p "$(curl -s -o /dev/null -w '%{http_code}' $U$p)" "$(curl -s -o /dev/null -w '%{content_type}' $U$p)"
done

echo "== 4. the listeners and rules, as written in the load balancer's configuration"
docker compose exec -T lb nginx -T 2>/dev/null | grep -E '^\s*(upstream |server_name|listen |location )' | sed 's/^ */  /' | head -40

echo "== 5. a target fails: stop one replica, 30 requests, then who answered"
docker stop aws-local-lab-api-2 >/dev/null; sleep 2
for i in $(seq 1 30); do curl -s -o /dev/null -m 5 -w '%{http_code}\n' $U/health; done | sort | uniq -c | awk '{printf "    %s answers with HTTP %s\n", $1, $2}'
spread 30
docker start aws-local-lab-api-2 >/dev/null
