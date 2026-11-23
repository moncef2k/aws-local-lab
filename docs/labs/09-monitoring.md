# Lab 09 — Monitoring (CloudWatch)

> **AWS equivalent:** Amazon CloudWatch (metrics, dashboards, logs; alarms are mentioned, not built) — and Amazon Managed Service for Prometheus / Managed Grafana for the tools used here  ·  **Time:** ~3 h  ·  **Difficulty:** ★★★
> **Builds on:** [Lab 08](./08-frontend-cdn.md)  ·  **Reference solution:** commits `f049902` (step 29), `1f7646f` (step 30), `fab29f2` (step 31), `b6e8bed` (step 32), `d4e7465` (step 33), `97b9075` (step 34) on `dev`

> **Status:** in progress. Steps 29–34 are written. Step 35 and the closing sections (5–11) come next.

## 1. What you will learn
- Explain the difference between **metrics** (numbers over time) and **logs** (events as text), and what each one is for.
- Name the three basic metric types — **counter**, **gauge**, **histogram** — and say which question each one answers.
- Make a FastAPI app **expose metrics** (request count, latency, errors) in the format Prometheus reads, without exploding the number of series.
- Explain **pull** vs **push** monitoring, and why Prometheus pulls.
- Map each piece of this lab (Prometheus, cAdvisor, Grafana, Loki) to its **CloudWatch** equivalent.

## 2. Theory

### 2.1 The concept
A running system is a black box. **Monitoring** is what lets you see inside it *while it runs*, so you notice a problem before your users tell you, and find the cause afterwards. Two kinds of data answer two different questions:

| | **Metrics** | **Logs** |
|---|---|---|
| What it is | **Numbers** sampled over time ("requests per second", "CPU %") | **Events** written as text ("GET /notes/7 → 404") |
| Size | Small and cheap: a few numbers per minute, however much traffic there is | Grows with the traffic: one line per event |
| Best for | "**Is** something wrong, and **since when**?" — graphs, trends, alerts | "**What exactly** happened?" — the details of one request or error |
| Lab steps | 29–34 | 35 |

A car dashboard is the analogy: the speedometer and the temperature gauge are **metrics** (you glance at them all the time, they tell you *something is off*); the **log** is the mechanic's detailed report on what broke.

**Three metric types**, which cover almost everything:
- **Counter**: a number that only goes **up** (it restarts at 0 when the process restarts). "Requests handled so far." You never read it as it is; you look at **how fast it grows** (requests *per second*).
- **Gauge**: a number that goes **up and down**. "Requests in progress now", "memory used", "queue length".
- **Histogram**: counts observations in **buckets** ("how many requests took under 5 ms, under 10 ms, under 25 ms..."). From the buckets you can compute **percentiles**: "95 % of requests took less than X". The **average** hides slow requests; the 95th percentile (**p95**) shows them.

**Labels** split one metric into several **series**: `http_requests_total{path="/health", status="200"}` and `{path="/notes", status="500"}` are two series of the same metric. They are what lets you ask "how many *errors* on *this route*?". The danger is **cardinality**: every different label value creates a new series kept in memory. A label such as the raw URL (`/notes/1`, `/notes/2`, ...) or a user id would create millions of series and crash the monitoring system. Labels must have **few, known values**: the *route template* (`/notes/{note_id}`), the status code.

**Pull or push?** Either the monitored program **sends** its numbers somewhere (push, what CloudWatch agents and the AWS SDK do), or a monitoring server **comes and reads** them every few seconds (pull, what Prometheus does). With pull, the app only has to *show* its numbers at an address (`/metrics`), the server knows which targets it expects (and notices when one **does not answer**: the metric `up` is `0`), and a program stuck in a loop cannot flood the server.

### 2.2 How AWS does it
| Piece | What it is |
|---|---|
| **CloudWatch Metrics** | The built-in metrics store. Every AWS service publishes metrics automatically (EC2 `CPUUtilization`, ALB `RequestCount` and `TargetResponseTime`, RDS `DatabaseConnections`...). A metric belongs to a **namespace** (`AWS/ApplicationELB`) and is split by **dimensions** (the equivalent of labels). Your own app can publish **custom metrics** (`PutMetricData`, or the **embedded metric format** in logs). |
| **CloudWatch Alarms** | "If metric X is above Y for N minutes, notify (SNS) or act (Auto Scaling)". |
| **CloudWatch Dashboards** | Graphs of metrics on one page. |
| **CloudWatch Logs** | Log groups and streams: ECS, Lambda and EC2 (via the agent) ship their logs there; **Logs Insights** queries them. |
| **Container Insights** | CPU and memory **per container** for ECS and EKS. |
| **Managed Prometheus + Managed Grafana** | AWS runs Prometheus-compatible storage and Grafana for you, for teams that already use these tools. Same ideas as this lab, no servers to run. |

Console: **CloudWatch → Metrics / Dashboards / Alarms / Log groups**.

### 2.3 How we reproduce it locally
| Concept | AWS | This lab |
|---|---|---|
| App-level metrics (requests, latency, errors) | custom metrics in CloudWatch; ALB `RequestCount`, `HTTPCode_Target_5XX_Count` | step 29: `/metrics` in the API (`prometheus-client`) |
| Metrics storage and queries | CloudWatch Metrics / Managed Prometheus | step 30: **Prometheus**, which pulls the metrics of the 3 replicas |
| Per-container CPU and memory | Container Insights | step 31: **cAdvisor** |
| Dashboards | CloudWatch Dashboards / Managed Grafana | steps 32–34: **Grafana**, dashboards provisioned from files |
| Log collection and search | CloudWatch Logs + Logs Insights | step 35: **Loki** + a log shipper, queried in Grafana |
| Alarms | CloudWatch Alarms + SNS | **not built** (a possible exercise) |
| Metrics of managed services (RDS, S3...) | automatic | not simulated: Postgres, Redis and SeaweedFS expose no metrics here |

### 2.4 Diagram
```mermaid
flowchart LR
  subgraph app["Lab 09 when finished"]
    api1["api replica 1<br/>/metrics"] & api2["api replica 2<br/>/metrics"] & api3["api replica 3<br/>/metrics"]
    cadv["cAdvisor<br/>container CPU and RAM"]
    prom[("Prometheus<br/>pulls every few seconds")]
    loki[("Loki<br/>logs")]
    graf["Grafana<br/>dashboards"]
  end
  prom -- "pull /metrics" --> api1 & api2 & api3
  prom -- "pull" --> cadv
  graf -- "query" --> prom
  graf -- "query" --> loki
  docker["container logs"] -- "shipper" --> loki
  you((You)) --> graf
```

## 3. Prerequisites
- [Lab 08](./08-frontend-cdn.md) completed (at least Lab 02): `make up` runs, `curl http://localhost:8088/health` answers. If port 80 is busy on your machine, `LB_HOST_PORT` in `.env` (the commands below use **8088**: replace it by yours).
- Nothing new to install: every new component of this lab is a pinned container image.

## 4. Steps

> Try each step yourself first, then compare with the reference commit.

### Step 29 — The API exposes `/metrics`
**Why:** before anything can *collect* numbers, the API has to *have* numbers and a place to show them. This step adds, inside the API, a counter of requests (by route and status code) and a histogram of how long they take, and a route `GET /metrics` that prints them as plain text. In AWS terms: the app starts publishing its own custom metrics.

**Do it.** Two files (plus the plan tick).

1. `api/requirements.txt`: add the library, pinned:
   ```text
   prometheus-client==0.26.0
   ```
2. `api/main.py`: three changes. The imports (`time`, `Request`, and four names from `prometheus_client`):
   ```python
   import time
   ...
   from fastapi import Depends, FastAPI, File, HTTPException, Path, Request, Response, UploadFile, status
   from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
   ```
   The two metrics and the **middleware** (a function that wraps *every* request), placed right after `log = ...`:
   ```python
   # Metrics (CloudWatch metrics in AWS): numbers kept in memory by this process and shown as text at
   # GET /metrics, for Prometheus to read (step 30). Each replica counts only its own requests.
   # The "path" label is the route template (/notes/{note_id}), never the real URL: one series per route,
   # not one per note id.
   REQUESTS = Counter("http_requests_total", "HTTP requests handled", ["method", "path", "status"])
   LATENCY = Histogram("http_request_duration_seconds", "Time to handle one request", ["method", "path"])


   @app.middleware("http")
   async def record_metrics(request: Request, call_next):
       if request.url.path == "/metrics":
           return await call_next(request)  # do not count the reads of the metrics themselves
       start = time.perf_counter()
       status_code = 500  # what is counted if the handler raises
       try:
           response = await call_next(request)
           status_code = response.status_code
           return response
       finally:
           route = request.scope.get("route")
           path = route.path if route else "unmatched"
           LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
           REQUESTS.labels(request.method, path, str(status_code)).inc()
   ```
   And the route, after `/whoami`:
   ```python
   @app.get("/metrics", include_in_schema=False)
   def metrics():
       """The metrics of THIS replica, in the text format Prometheus reads."""
       return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
   ```
   | Line | What it does | If you change or remove it |
   |---|---|---|
   | `Counter("http_requests_total", ..., ["method", "path", "status"])` | A counter with three **labels**. `.labels(...).inc()` adds 1 to the series for that combination. The name ends in `_total`: the convention for counters. | A missing label means you can no longer split the numbers (for example errors by route). |
   | `Histogram("http_request_duration_seconds", ...)` | Times each request. Seconds are the standard unit. The default **buckets** go from 5 ms to 10 s. | Buckets that do not fit your latencies give poor percentiles (everything lands in the first bucket, as here: all calls are under 5 ms). |
   | `@app.middleware("http")` | Registers the function so it runs **around every request**: the code before `call_next` runs on the way in, the code after it on the way out. | Without it you would have to add timing code to each of the routes. |
   | `if request.url.path == "/metrics"` | Reading the metrics does not count as traffic. | Prometheus's own reads (every few seconds, from step 30) would show up as requests and hide the real traffic. |
   | `status_code = 500` before the `try` | If the handler **raises**, `call_next` raises too and `status_code` is never set: the request is counted as a `500`, then the error continues. | Without it a crashing request would be **missing** from the error count, exactly when you need it. |
   | `finally:` | Runs whether the request succeeded or failed. | |
   | `route = request.scope.get("route")` and `route.path` | The route that matched, as its **template** (`/notes/{note_id}`). A request that matches no route (a mistyped URL) has no route and is labelled `unmatched`. | Using `request.url.path` instead puts every note id and every random URL into a label: **cardinality explosion** (see 2.1). |
   | `generate_latest()` and `CONTENT_TYPE_LATEST` | Renders all metrics of this process as text, with the content type Prometheus expects. | |
   | `include_in_schema=False` | Keeps `/metrics` out of the generated docs (`/docs`): it is for machines. | |

3. Rebuild and restart the replicas (the image changes: a new dependency):
   ```bash
   docker compose up -d --build --wait api
   ```
   ```text
    Container aws-local-lab-api-2 Healthy
    Container aws-local-lab-api-3 Healthy
    Container aws-local-lab-api-1 Healthy
   ```
   (The last lines of the output.)

**Check 1 — the step's check: `curl /metrics` shows `http_requests_total`.** First some traffic through the load balancer, then the read:
```bash
U=http://127.0.0.1:8088
for i in $(seq 1 30); do curl -s -o /dev/null $U/health; done
for i in 1 2 3; do curl -s -o /dev/null $U/whoami; done
curl -s -o /dev/null $U/notes
curl -s -o /dev/null $U/notes/999999       # a note that does not exist: 404
curl -s -o /dev/null $U/nothing            # a path that does not exist: 404 too
curl -s -o /dev/null -X POST $U/health     # a method that is not allowed: 405
curl -s $U/metrics | grep '^http_requests_total'
```
```text
http_requests_total{method="GET",path="/health",status="200"} 12.0
http_requests_total{method="GET",path="/whoami",status="200"} 1.0
http_requests_total{method="GET",path="/notes/{note_id}",status="404"} 1.0
```
The line format is `name{label="value",...} number`, one line per **series**. Remember that the load balancer sends each request to **one** of the 3 replicas, so each replica only knows its share of the traffic: this answer comes from one replica and shows 12 `/health` calls out of the 30 (the rest went to the other two).

**Check 2 — each replica separately, and what the labels look like.** `docker compose exec --index N api` runs a command inside replica number N; Python's standard library does the request (the image has no `curl`):
```bash
for n in 1 2 3; do
  docker compose exec -T --index $n api python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/metrics').read().decode())" | grep -E '^http_requests_total'
done
```
Reduced to the combinations seen across the three replicas (`sort | uniq -c` counts how many replicas had each):
```text
      3 GET /health 200
      1 GET /notes 200
      1 GET /notes/{note_id} 404
      3 GET /whoami 200
      1 GET unmatched 404
      1 POST /health 405
```
**What it means:** one series per **route and status**, whatever the id: `/notes/999999` is recorded as `/notes/{note_id}`, and the mistyped `/nothing` as `unmatched`. A `404` from the code (note not found) and a `404` from no matching route are told apart by the label. The `/health` sum over the three replicas is 38 for 30 requests: the 8 extra are most likely the container health checks of Compose: each replica's own check calls its `/health`, and the load balancer's check calls `/health` through the load balancer (I did not count them one by one). (The counters count since the replicas started, a few seconds earlier.)

**Check 3 — the latency histogram** (one replica, only the `/health` series and a few buckets):
```text
# HELP http_request_duration_seconds Time to handle one request
# TYPE http_request_duration_seconds histogram
http_request_duration_seconds_bucket{le="0.005",method="GET",path="/health"} 13.0
http_request_duration_seconds_bucket{le="0.01",method="GET",path="/health"} 13.0
http_request_duration_seconds_bucket{le="0.025",method="GET",path="/health"} 13.0
http_request_duration_seconds_bucket{le="0.1",method="GET",path="/health"} 13.0
http_request_duration_seconds_bucket{le="+Inf",method="GET",path="/health"} 13.0
http_request_duration_seconds_count{method="GET",path="/health"} 13.0
http_request_duration_seconds_sum{method="GET",path="/health"} 0.008805713994661346
```
A histogram is made of three kinds of lines. **`_bucket{le="X"}`**: how many observations took **at most** X seconds (`le` = "less than or equal"; buckets are cumulative, `+Inf` counts everything). **`_count`**: how many observations in all. **`_sum`**: the total of all durations. Here all 13 `/health` calls were under 5 ms (the first bucket already holds 13), and 13 calls took 0.0088 s **in total**, about 0.7 ms each: the average is `_sum / _count`. With these numbers every percentile falls in the first bucket; the histogram becomes interesting under load and on slower routes (step 38).

**Check 4 — a failing request is counted as a `500`.** Stop Postgres, call the notes list (it needs the database), start Postgres again:
```bash
docker compose stop postgres
for i in 1 2 3; do curl -s -o /dev/null -w 'GET /notes -> HTTP %{http_code}\n' http://127.0.0.1:8088/notes; done
for n in 1 2 3; do docker compose exec -T --index $n api python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/metrics').read().decode())" | grep -E '^http_requests_total.*status="500"'; done
docker compose start postgres
```
```text
GET /notes -> HTTP 500
GET /notes -> HTTP 500
GET /notes -> HTTP 500
http_requests_total{method="GET",path="/notes",status="500"} 1.0
http_requests_total{method="GET",path="/notes",status="500"} 1.0
http_requests_total{method="GET",path="/notes",status="500"} 1.0
```
After `docker compose start postgres` and a 12 s wait, a new request answered:
```text
GET /notes -> HTTP 200
```
Each replica took one of the three failing requests and counted it as a `500` on the route `/notes`. This is the number that an **error-rate panel** and an alarm are built on (steps 33 and later).

**Regression check — the whole suite:**
```bash
make test
```
```text
02_failover: all checks passed
02_load_balancing: all checks passed
03_network_isolation: all checks passed
04_persistence: all checks passed
05_cache: all checks passed
06_storage: all checks passed
07_async: all checks passed
```
The first run of the suite ended with `FAIL only 59 of 60 requests succeeded with one replica dead` in `02_failover` and exit code 2, the known intermittent failure of [Lab 02](./02-load-balancing.md); the other six scripts passed. Run alone a few seconds later, `bash tests/02_failover.sh` printed `PASS 60 of 60 requests succeeded with one replica dead` and `02_failover: all checks passed`.

**What just happened:**
- The API now **measures itself**: each request adds 1 to a counter and one observation to a histogram, in memory, inside the replica that served it. Nothing is sent anywhere yet; `GET /metrics` is just a window on those numbers.
- The labels are **route templates and status codes**, so the number of series stays small and fixed (a handful of routes × a few statuses), however many notes exist.
- Counters live in the **memory of one replica**: they restart at 0 when the container restarts, and three replicas give three partial answers. Putting them together is the job of **Prometheus** (step 30), which pulls every replica and adds them up; that is also why a counter is read as a **rate**, not as a raw number.
- **Not done / to know:** `/metrics` is reachable from outside through the load balancer (`http://localhost:8088/metrics`) because the `location /` rule sends every path to the API. It exposes no secrets, but in a real system you would not publish it to users: Prometheus would read it on the private network only. We leave it open for now: closing it (for example a `location = /metrics` that refuses outside callers in `lb/nginx.conf`) is **not** in the plan yet, and is a candidate small step if you want it. The middleware only counts HTTP requests: the worker's jobs have no metrics yet.

### Step 30 — Prometheus scrapes the three replicas
**Why:** step 29 gave every replica a `/metrics` page, but nobody reads it. **Prometheus** is the program that does: every few seconds it **pulls** `/metrics` from each target, stores the numbers with a timestamp, and answers questions about them (**PromQL**). It is the lab's stand-in for the CloudWatch metrics store (or Amazon Managed Service for Prometheus). The interesting part is *finding* the replicas: they come and go, and each has its own address.

**Do it.** Four files (plus the plan tick).

1. `monitoring/prometheus/prometheus.yml`: what to scrape and how often.
   ```yaml
   # Prometheus configuration (read-only, mounted by docker-compose.yml).
   # Prometheus PULLS: every scrape_interval it opens http://<target>/metrics and stores the numbers.

   global:
     scrape_interval: 5s       # how often to read every target (15-60 s is more usual; 5 s makes the lab lively)
     evaluation_interval: 15s  # how often rules are evaluated (no rules yet)

   scrape_configs:
     # The 3 API replicas. The Docker DNS name "api" answers with the address of EVERY replica, so one
     # DNS query finds all of them, and a replica that is added, removed or re-created is picked up
     # at the next refresh. (Like ECS service discovery or Kubernetes endpoints in a real setup.)
     - job_name: api
       metrics_path: /metrics
       dns_sd_configs:
         - names: ["api"]
           type: A
           port: 8000
           refresh_interval: 5s

     # Prometheus also exposes metrics about itself.
     - job_name: prometheus
       static_configs:
         - targets: ["localhost:9090"]
   ```
   | Line | What it does | If you change or remove it |
   |---|---|---|
   | `scrape_interval: 5s` | Read every target every 5 seconds. | Longer (15–60 s is usual in production) means fewer data points and slower reaction; 5 s keeps the lab lively. |
   | `job_name: api` | A **job** is a group of targets with the same role; its name becomes the label `job="api"` on every series. | |
   | `metrics_path: /metrics` | The path to read (this is also the default). | |
   | `dns_sd_configs` with `names: ["api"]`, `type: A`, `port: 8000` | **DNS service discovery**: Prometheus asks Docker's DNS for the **A records** of the name `api`, which returns the address of **every** replica, and scrapes each on port 8000. | With `static_configs` and a fixed list you would have to edit the file whenever a replica is added or restarted with a new address. |
   | `refresh_interval: 5s` | Ask DNS again every 5 s, so new or removed replicas are noticed. | |
   | `job_name: prometheus`, `localhost:9090` | Prometheus also scrapes its own `/metrics`. | |

2. `docker-compose.yml`: a `prometheus` service, a volume for its data, and the load balancer waits for it:
   ```yaml
     lb:
       # ...
       depends_on:
         # ...
         prometheus:
           condition: service_healthy

     # (new service)
     prometheus:
       image: prom/prometheus:v3.16.0
       command:
         - --config.file=/etc/prometheus/prometheus.yml
         - --storage.tsdb.path=/prometheus
         # Keep two days of numbers: plenty for a lab, and the disk does not fill up.
         - --storage.tsdb.retention.time=2d
       volumes:
         - ./monitoring/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro
         - promdata:/prometheus
       networks:
         - private
       healthcheck:
         test: ["CMD", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:9090/-/healthy"]
         interval: 10s
         timeout: 3s
         retries: 3
         start_period: 5s

   volumes:
     # ...
     promdata:
   ```
   | Line | What it does | If you change or remove it |
   |---|---|---|
   | `image: prom/prometheus:v3.16.0` | Pinned version of the official image. | `latest` would change under you. |
   | `--config.file=...` | Where the configuration is, inside the container (the file mounted below). | |
   | `--storage.tsdb.path=/prometheus` and `promdata:/prometheus` | The time-series database lives in a **named volume**, so the history survives a restart of the container. | Without the volume the history is lost at every re-creation. |
   | `--storage.tsdb.retention.time=2d` | Delete data older than two days. | The default is 15 days: more disk. |
   | `./monitoring/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro` | The configuration, read-only. | |
   | `networks: - private` | Prometheus is on the **private** network only, like the database: no published port, no route out. It can reach the replicas, which are on that network. | |
   | `healthcheck` with `/-/healthy` | Prometheus's own "I am alive" URL. | |
   | `lb: depends_on: prometheus: condition: service_healthy` | The load balancer starts after Prometheus is ready. | |

3. `lb/nginx.conf`: a new host name for the web page, in the same style as `s3.localhost`:
   ```nginx
       # The metrics server, same trick: Prometheus has no published port, the load balancer is the door.
       upstream prometheus {
           zone prometheus 64k;
           resolver 127.0.0.11 valid=5s;
           server prometheus:9090 resolve;
       }

       # Requests for the host name prometheus.localhost show the Prometheus web page.
       server {
           listen 80;
           server_name prometheus.localhost;

           location / {
               proxy_pass http://prometheus;
               proxy_set_header Host $host;
           }
       }
   ```
   `prometheus.localhost` is chosen by the `Host` header, so `http://prometheus.localhost:8088/` shows the Prometheus page while `http://localhost:8088/` is still the application. The `resolver ... resolve` pair makes Nginx look the name `prometheus` up again every 5 s (the trick of step 4), so a re-created Prometheus is found without restarting the load balancer.

4. `scripts/screenshot.sh`: a small addition, needed for the screenshot below. The Prometheus page keeps one request open for ever (`/api/v1/notifications/live`, a stream of notifications), so the script's default wait, "until the network is idle", never finishes and times out after 30 s (see Troubleshooting). `SHOT_WAIT_UNTIL=load` takes the picture after the page has loaded instead; the default is unchanged.

**Start it and check the configuration first.** `promtool` is the tool that comes with Prometheus; it checks a configuration file without starting anything:
```bash
export MSYS_NO_PATHCONV=1      # Git Bash on Windows: do not rewrite /cfg into a Windows path
docker run --rm -v "$(pwd -W)/monitoring/prometheus:/cfg:ro" --entrypoint promtool prom/prometheus:v3.16.0 check config /cfg/prometheus.yml
docker compose up -d --wait
docker compose exec -T lb nginx -t
docker compose exec -T lb nginx -s reload
```
```text
Checking /cfg/prometheus.yml
 SUCCESS: /cfg/prometheus.yml is valid prometheus config file syntax

 Container aws-local-lab-prometheus-1 Healthy
 Container aws-local-lab-api-1 Healthy
 Container aws-local-lab-api-2 Healthy
 Container aws-local-lab-api-3 Healthy
nginx: configuration file /etc/nginx/nginx.conf test is successful
```
(The last lines of the output of each command, trimmed. `$(pwd -W)` is Git Bash's way to write the current folder as a Windows path: on Linux or macOS use `$(pwd)`. `docker compose up -d` does not re-create `lb` when only its mounted `nginx.conf` changed, hence the explicit `nginx -s reload`, as in Lab 08.)

**Check 1 — the step's check: three targets are up.** Prometheus answers on `prometheus.localhost` through the load balancer. Its HTTP API lists the targets:
```bash
P=http://prometheus.localhost:8088
curl -s -o /dev/null -w 'GET %{url} -> HTTP %{http_code}\n' $P/-/healthy
curl -s $P/-/healthy
curl -s $P/api/v1/targets | python -c "
import sys, json
for t in json.load(sys.stdin)['data']['activeTargets']:
    print(f\"  job={t['labels']['job']:<11} instance={t['labels']['instance']:<18} health={t['health']:<5} scrapeUrl={t['scrapeUrl']}\")"
docker compose ps api -q | xargs docker inspect --format '  {{.Name}} {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}'
```
```text
GET http://prometheus.localhost:8088/-/healthy -> HTTP 200
Prometheus Server is Healthy.
  job=api         instance=172.22.0.8:8000    health=up    scrapeUrl=http://172.22.0.8:8000/metrics
  job=api         instance=172.22.0.9:8000    health=up    scrapeUrl=http://172.22.0.9:8000/metrics
  job=api         instance=172.22.0.7:8000    health=up    scrapeUrl=http://172.22.0.7:8000/metrics
  job=prometheus  instance=localhost:9090     health=up    scrapeUrl=http://localhost:9090/metrics
  /aws-local-lab-api-1 172.22.0.7
  /aws-local-lab-api-2 172.22.0.8
  /aws-local-lab-api-3 172.22.0.9
```
(Python only formats the JSON, which would otherwise be one long line.) The three `api` targets are the three replicas: their addresses are exactly those of `api-1`, `api-2` and `api-3` (the last three lines), found by **one DNS query**, not listed by hand. All have `health=up`: the last scrape succeeded. The page of the same list, in a real browser (the step's screenshot):

![The Prometheus "Target health" page: job api 3/3 up with the three replica addresses, job prometheus 1/1 up](./images/lab-09/step-30-targets.png)

**Check 2 — querying the numbers (PromQL).** Prometheus has added a label `instance` to every series (the address it scraped) and a metric `up` (1 = the last scrape worked). First 60 requests to `/whoami`, then four questions, asked through the HTTP API (`/api/v1/query`); the same expressions can be typed in the **Graph** page of the web UI:
```bash
P=http://prometheus.localhost:8088
q() {   # q 'EXPRESSION': ask Prometheus and print one line per series
  curl -s -G $P/api/v1/query --data-urlencode "query=$1" | python -c "
import sys, json
d = json.load(sys.stdin)['data']['result']
for r in sorted(d, key=lambda r: str(r['metric'])):
    m = {k: v for k, v in r['metric'].items() if k not in ('__name__', 'job')}
    print('  ', m if m else '', '=>', r['value'][1])
if not d: print('   (no result)')"
}
for i in $(seq 1 60); do curl -s -o /dev/null http://127.0.0.1:8088/whoami; done; sleep 7
q 'sum(http_requests_total{path="/whoami"})'
q 'sum by (instance) (http_requests_total{path="/whoami"})'
q 'sum(rate(http_requests_total[1m]))'
q 'count(up{job="api"} == 1)'
```
```text
1) sum(http_requests_total{path="/whoami"})   (all replicas added up)
    => 170
2) sum by (instance) (http_requests_total{path="/whoami"})   (one line per replica)
   {'instance': '172.22.0.7:8000'} => 23
   {'instance': '172.22.0.8:8000'} => 73
   {'instance': '172.22.0.9:8000'} => 74
3) sum(rate(http_requests_total[1m]))   (requests per second, all routes, last minute)
    => 1.4130960153153833
4) count(up{job="api"} == 1)   (replicas that answer)
    => 3
```
(`q` is the small shell function defined at the top of that block: `curl -G --data-urlencode "query=..."` plus a few lines of Python to print the result. It is not part of the repository.) **What each one says:**
1. **`sum(...)`** adds the series of all replicas: the problem of step 29 (each replica only knows its share) is solved. The total is 170, not 60: the counters count since each replica **started**, and the tests had already sent traffic to them (and restarted some).
2. **`sum by (instance)`** keeps one line per replica: the shares are uneven (23, 73, 74) for the same reason; I did not trace them one by one. The load balancer's rotation is even, but the replicas were not all started at the same time.
3. **`rate(...[1m])`** is the **per-second growth** of a counter over the last minute: about 1.4 requests per second (the health checks and Prometheus's own cadence are included). This, not the raw counter, is what dashboards show (step 33).
4. **`count(up{job="api"} == 1)`** counts the replicas that answered the last scrape: 3.

**Check 3 — Prometheus notices a dead replica.** Stop `api-2`, wait about 12 s (two or three scrapes), look at `up`, start it again:
```bash
docker stop aws-local-lab-api-2
sleep 12
q 'up{job="api"}'
q 'count(up{job="api"} == 1)'
docker compose up -d --wait api
sleep 12
q 'up{job="api"}'
```
```text
   {'instance': '172.22.0.7:8000'} => 1
   {'instance': '172.22.0.8:8000'} => 0
   {'instance': '172.22.0.9:8000'} => 1
   count(up{job="api"} == 1):
    => 2
 Container aws-local-lab-api-3 Healthy
== after restart:
   {'instance': '172.22.0.7:8000'} => 1
   {'instance': '172.22.0.8:8000'} => 1
   {'instance': '172.22.0.9:8000'} => 1
```
(The lines `count(up{job="api"} == 1):` and `== after restart:` are `echo` labels of my script.) I did not check whether Docker's DNS still lists a stopped container: here, 12 s after the stop, the series was still there with value `0`; at a later DNS refresh the target may disappear instead, and its series would then go stale. The stopped replica's series has `up = 0` and the count of live replicas drops to 2: with **pull**, a target that does not answer is noticed by definition (a program that pushes would just go silent). After the restart all three are `1` again; the replica came back at the **same address** here (`172.22.0.8`), so no new series appeared, but had the address changed the next DNS refresh would have found it.

**Regression check — the whole suite:**
```bash
make test
```
```text
02_failover: all checks passed
02_load_balancing: all checks passed
03_network_isolation: all checks passed
04_persistence: all checks passed
05_cache: all checks passed
06_storage: all checks passed
07_async: all checks passed
```
(The summaries only; the exit code of `make` was 0.) `03_network_isolation` still passes: Prometheus is on the private network and has no published port.

**What just happened:**
- A new component, **Prometheus**, pulls the metrics of all replicas every 5 s, **discovering** them through DNS, and keeps two days of history in a volume. The Docker DNS name `api` plays the role of a service registry (in ECS: service discovery; in Kubernetes: the endpoints of a Service).
- The numbers of the three replicas can now be **added up** (`sum`), **compared** (`by (instance)`), turned into **rates** (`rate`) and checked for **health** (`up`): that is the raw material of the dashboards of steps 33 and 34.
- Prometheus is **not reachable from outside directly**: it sits on the private network and the load balancer shows its page under its own host name, the same pattern as `s3.localhost`.
- **Not done:** no alerting rules (a CloudWatch alarm would be the equivalent), no `/metrics` on the load balancer, Postgres, Redis or the worker (step 31 adds per-container CPU and memory instead), and the history is two days only.

### Step 31 — cAdvisor: CPU and memory per container
**Why:** step 29 measures what the **application** does (requests, latency, errors). It says nothing about what the **containers** cost: how much CPU, memory and network each one uses. In AWS that is **Container Insights** (for ECS and EKS) or the EC2 metrics `CPUUtilization` and `NetworkIn`. Locally, **cAdvisor** (*Container Advisor*, a Google tool) plays that role: it reads the usage counters that the Linux kernel keeps for every container and publishes them in the same `/metrics` format, so Prometheus can scrape them like the API's.

**The theory in five lines.**
1. A container is a normal Linux process (or group of processes) with limits. The kernel groups them in a **cgroup** (*control group*) and counts, for each cgroup, the CPU time used, the memory held, the bytes sent and received.
2. cAdvisor does not measure anything itself: it **reads those counters** from the filesystem (`/sys/fs/cgroup`) and from Docker, and adds the container's name and labels.
3. Docker Desktop runs all containers in **one small Linux virtual machine**. cAdvisor, as a container in that VM, sees the other containers' cgroups through read-only mounts of the VM's own folders (`/`, `/sys`, `/var/lib/docker`...): "the host" in the compose file below means that VM.
4. `container_cpu_usage_seconds_total` is a **counter** of CPU seconds consumed since the container started: as for requests, you read it with `rate(...)`: the rate of CPU seconds per second is the **number of cores** being used (0.5 = half a core).
5. `container_memory_working_set_bytes` is a **gauge**: the memory the container is really holding now (the figure Kubernetes watches for memory pressure).

**Do it.** Two files (plus the plan tick).

1. `docker-compose.yml`: the `cadvisor` service:
   ```yaml
     cadvisor:
       image: ghcr.io/google/cadvisor:v0.60.6
       command:
         # Only containers (not every system service), and only the three groups of metrics we use:
         # fewer series for Prometheus to store.
         - --docker_only=true
         - --enable_metrics=cpu,memory,network
         - --housekeeping_interval=10s
         # Without this every series would carry ~15 labels copied from the container; keep two.
         - --store_container_labels=false
         - --whitelisted_container_labels=com.docker.compose.service,com.docker.compose.project
       volumes:
         - /:/rootfs:ro
         - /var/run:/var/run:ro
         - /sys:/sys:ro
         - /var/lib/docker/:/var/lib/docker:ro
         - /dev/disk/:/dev/disk:ro
       networks:
         - private
       healthcheck:
         test: ["CMD", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
         interval: 10s
         timeout: 3s
         retries: 3
         start_period: 10s
   ```
   | Line | What it does | If you change or remove it |
   |---|---|---|
   | `image: ghcr.io/google/cadvisor:v0.60.6` | Pinned version. cAdvisor's old registry (`gcr.io/cadvisor/cadvisor`) stops at older tags: this version exists only on GitHub's registry (see Troubleshooting). | |
   | `--docker_only=true` | Report Docker containers only, not every system service of the VM. | Default: several hundred extra series for things that are not your containers. |
   | `--enable_metrics=cpu,memory,network` | Publish only these three groups. (The default also covers disk I/O, TCP/UDP statistics and more.) | Add `disk` or `diskIO` when you want them. |
   | `--housekeeping_interval=10s` | Read the counters every 10 s (default 1 s: more CPU for numbers Prometheus reads every 5 s anyway). | |
   | `--store_container_labels=false` and `--whitelisted_container_labels=...` | Do not copy **all** the container's labels onto every series (about 15 for a Compose container, including host paths and image ids); keep only the Compose **service** and **project** names. | Remove them and every series carries long, mostly useless labels, and the numbers of series and bytes grow. |
   | `volumes: /:/rootfs:ro`, `/var/run`, `/sys`, `/var/lib/docker/`, `/dev/disk/` (all `:ro`) | Read-only views of the VM, where the kernel counters and Docker's data live. | Without them cAdvisor starts but sees no containers. |
   | `networks: - private` | Same as Prometheus: private network only, nothing published. | |
   | `healthcheck` on `/healthz` | cAdvisor's own "alive" URL. | |

2. `monitoring/prometheus/prometheus.yml`: one more job:
   ```yaml
     # Per-container CPU, memory and network (cAdvisor). One target: it reports on every container.
     - job_name: cadvisor
       static_configs:
         - targets: ["cadvisor:8080"]
   ```
   Unlike the API, cAdvisor is **one** target that reports on **every** container, so a fixed address is enough (no DNS discovery needed).

**Start it and tell Prometheus.** `docker compose up -d --wait cadvisor` starts the new container. Prometheus only reads its configuration file at start and when it receives a **SIGHUP** signal; sending that signal reloads the configuration without losing the stored data:
```bash
docker compose up -d --wait cadvisor
docker compose kill -s HUP prometheus
```
```text
 Container aws-local-lab-cadvisor-1 Started
 Container aws-local-lab-cadvisor-1 Waiting
 Container aws-local-lab-cadvisor-1 Healthy
 Container aws-local-lab-prometheus-1 Killing
 Container aws-local-lab-prometheus-1 Killed
```
(The word "Killing" is only how Compose names *sending a signal*: Prometheus kept running, `docker compose ps` still showed it `Up 19 minutes (healthy)` and its log says `Loading configuration file` then `Completed loading of configuration file`.)

**Check 1 — the step's check: `container_cpu_usage_seconds_total` returns series.** A few seconds later the target list has a fifth entry:
```text
  job=api         instance=172.22.0.8:8000    health=up
  job=api         instance=172.22.0.9:8000    health=up
  job=api         instance=172.22.0.10:8000   health=up
  job=cadvisor    instance=cadvisor:8080      health=up
  job=prometheus  instance=localhost:9090     health=up
```
(Same command as in step 30, `curl -s $P/api/v1/targets`. The replica addresses changed since step 30: the replicas were re-created in between, and DNS discovery followed.) Now the query, with the same `q` helper as in step 30 (slightly extended to leave out the labels `job`, `instance` and `id`):
```text
1) the step's check: container_cpu_usage_seconds_total returns series (count, then one lab container):
    => 25.0
   {'container_label_com_docker_compose_project': 'aws-local-lab', 'container_label_com_docker_compose_service': 'api', 'cpu': 'total', 'image': 'aws-local-lab-api:0.1.0', 'name': 'aws-local-lab-api-1'} => 34.4074
```
```promql
count(container_cpu_usage_seconds_total)
container_cpu_usage_seconds_total{name="aws-local-lab-api-1"}
```
25 series are returned, and `api-1` has used **34.4 CPU seconds** since it started. The labels tell which container it is: `name`, `image`, and the two Compose labels we kept. (`cpu="total"`: the total over all processors.) **Why 25, when the lab has 11 containers?** cAdvisor sees *every* container of the Docker Desktop VM, including those of **other** projects running on the same machine. That is why the next queries filter on `container_label_com_docker_compose_project="aws-local-lab"`.

**Check 2 — one series per lab container.**
```promql
count by (container_label_com_docker_compose_service) (container_memory_working_set_bytes{container_label_com_docker_compose_project="aws-local-lab"})
```
```text
   {'container_label_com_docker_compose_service': 'api'} => 3.0
   {'container_label_com_docker_compose_service': 'cadvisor'} => 1.0
   {'container_label_com_docker_compose_service': 'frontend'} => 1.0
   {'container_label_com_docker_compose_service': 'lb'} => 1.0
   {'container_label_com_docker_compose_service': 'postgres'} => 1.0
   {'container_label_com_docker_compose_service': 'prometheus'} => 1.0
   {'container_label_com_docker_compose_service': 'redis'} => 1.0
   {'container_label_com_docker_compose_service': 's3'} => 1.0
   {'container_label_com_docker_compose_service': 'worker'} => 1.0
```
Nine services, eleven containers (`api` has three): the whole lab, and nothing of the other projects.

**Check 3 — CPU per container under load, and memory.** 300 requests to `/health` through the load balancer, then:
```promql
sum by (name) (rate(container_cpu_usage_seconds_total{container_label_com_docker_compose_project="aws-local-lab"}[1m]))
sum by (name) (container_memory_working_set_bytes{container_label_com_docker_compose_project="aws-local-lab"}) / 1024 / 1024
```
```text
   {'name': 'aws-local-lab-api-1'} => 0.0291
   {'name': 'aws-local-lab-api-2'} => 0.0324
   {'name': 'aws-local-lab-api-3'} => 0.0292
   {'name': 'aws-local-lab-cadvisor-1'} => 0.0096
   {'name': 'aws-local-lab-frontend-1'} => 0.0023
   {'name': 'aws-local-lab-lb-1'} => 0.0045
   {'name': 'aws-local-lab-postgres-1'} => 0.0029
   {'name': 'aws-local-lab-prometheus-1'} => 0.0063
   {'name': 'aws-local-lab-redis-1'} => 0.0045
   {'name': 'aws-local-lab-s3-1'} => 0.0066
   {'name': 'aws-local-lab-worker-1'} => 0.0002

   {'name': 'aws-local-lab-api-1'} => 96.5586
   {'name': 'aws-local-lab-api-2'} => 93.8203
   {'name': 'aws-local-lab-api-3'} => 93.8203
   {'name': 'aws-local-lab-cadvisor-1'} => 19.8164
   {'name': 'aws-local-lab-frontend-1'} => 13.5859
   {'name': 'aws-local-lab-lb-1'} => 14.0938
   {'name': 'aws-local-lab-postgres-1'} => 29.7773
   {'name': 'aws-local-lab-prometheus-1'} => 65.7852
   {'name': 'aws-local-lab-redis-1'} => 3.9375
   {'name': 'aws-local-lab-s3-1'} => 166.375
   {'name': 'aws-local-lab-worker-1'} => 50.9766
```
**How to read it:** the first list is CPU in **cores** (0.0291 = about 3 % of one core), averaged over the last minute: the three API replicas are the busiest, as expected after 300 requests spread over them, and the worker, with nothing to do, is at 0.0002. The second list is memory in **MiB**: the API replicas hold about 94–97 MiB each, the object store (`s3`, SeaweedFS) is the heaviest at 166 MiB, Redis the lightest at 4 MiB. (The 1-minute rate also contains the quiet seconds, so it understates the burst.) These are exactly the two panels of step 34.

**Check 4 — what the options save.** The same cAdvisor, first with its **defaults** (every container label, every default metric, system services included; a trial run outside Compose), then as configured above (the trial was a `docker run --privileged` of the same image with all its default options):
```bash
curl -s http://127.0.0.1:8099/metrics | grep -c '^container_'                         # trial run, defaults
docker compose exec -T prometheus wget -q -O - http://cadvisor:8080/metrics | grep -c '^container_'   # the lab's service
```
```text
3740
1172
```
(`grep -c` counts the matching lines: one line per series. The trial container, published on port 8099 only for this measurement, was removed afterwards.) The three options together (Docker containers only, three metric groups, two labels) cut the number of series **by about two thirds**; the trial run did not isolate the effect of each one. Two more checks that the options did what they say:
```text
network metric present:
    => 37.0
disk metrics (disabled) present:
   (no result)
```
`container_network_receive_bytes_total` exists (37 series), and `container_fs_usage_bytes`, a *disk* metric we did not enable, returns nothing. A raw sample of what Prometheus reads for Redis (`name` kept, other labels cut with `sed` for width):
```text
container_cpu_usage_seconds_total{name="aws-local-lab-redis-1",...} 0.495778 1795434633174
container_memory_working_set_bytes{name="aws-local-lab-redis-1",...} 4.378624e+06 1795434633174
container_network_receive_bytes_total{name="aws-local-lab-redis-1",...} 19142 1795434633174
```
The last number is a timestamp in milliseconds: cAdvisor stamps the values with the moment it read them.

**Regression check — the whole suite.** The first run after adding cAdvisor ended with `07_async: FAILED` (the first job request was answered `202`, but the answer did not say `queued` and the job was then not found: status `none`; the other six scripts passed). Run alone, a minute later, `bash tests/07_async.sh` passed all its checks, and a second `make test` passed all seven scripts with exit code 0:
```text
02_failover: all checks passed
02_load_balancing: all checks passed
03_network_isolation: all checks passed
04_persistence: all checks passed
05_cache: all checks passed
06_storage: all checks passed
07_async: all checks passed
```
I could not find the cause of the single failure. At the moment I looked, every container showed `Up 2 minutes`, i.e. the whole stack had been re-created shortly before, which fits the already known "first requests after a restart can fail" behaviour of this lab (Troubleshooting of Labs 06 and 07), but I did not prove it, and I cannot exclude an effect of the added containers. It happened once and did not come back; if it does, run `make test` again and look at `docker compose logs api worker redis` right after.

**What just happened:**
- A second source of metrics joined the first: **cAdvisor**, which turns the kernel's per-container counters into Prometheus metrics. Together with the API's own metrics you can now ask both "how many requests per second?" and "what does it cost in CPU and memory?".
- The numbers are **raw material**: a counter of CPU seconds becomes useful through `rate()`, memory is a gauge read as it is, and the Compose labels let you pick this project's containers out of everything else on the machine.
- The cost was kept low on purpose: only what we plot (CPU, memory, network), only Docker containers, two labels instead of fifteen, one read every 10 s.
- **Not done / to know:** cAdvisor reads a **virtual machine's** kernel on Docker Desktop, so on Linux the same configuration reads your real host. It needs wide read access to the host's folders (`/`, `/sys`, `/var/lib/docker`), the reason such an agent runs on the private network only and is never published. No alerts yet, and no limits on the containers (`mem_limit`, `cpus`), so "usage" cannot yet be compared to a ceiling.

### Step 32 — Grafana, with the Prometheus datasource already in place
**Why:** Prometheus stores numbers and answers queries, but its own page is a workbench, not a dashboard. **Grafana** is the program that **draws**: you give it a *datasource* (where numbers come from) and *dashboards* (which graphs to draw), and it asks the datasource, live, each time a page is open. It is the lab's stand-in for **CloudWatch Dashboards**, or for **Amazon Managed Grafana** if you already use Grafana. Two points matter more than the web page itself:
1. **Grafana stores no metrics.** Its database holds users, preferences and dashboards; the numbers stay in Prometheus. Remove Grafana and nothing measured is lost.
2. **Provisioning**: instead of clicking "Add data source" in the web page (which nobody can reproduce), the datasource is described in a **file** that Grafana reads at start. A re-created Grafana gets exactly the same configuration, and step 33 will do the same for the dashboards. This is *configuration as code*, the idea behind CloudFormation and Terraform.

**Do it.** Four files, plus one line in your own `.env`.

1. `.env.example` (and **your own** `.env`): the password of Grafana's `admin` user. It follows the rule of the other passwords: **no default**, so a missing value stops Compose with a clear message, and the real value lives only in `.env`, which is never committed:
   ```text
   GRAFANA_ADMIN_PASSWORD=change-me-local-only
   ```
   In `.env` use a local value of your own (never a real password). With a `!` prefix in the Claude Code prompt, or in any terminal, append it without opening the file: `echo 'GRAFANA_ADMIN_PASSWORD=your-local-value' >> .env` (`>>` appends; a single `>` would erase the file). **Choose it before the first start**: Grafana stores the password in its database the first time it starts, and later changes of the variable do not change it (Troubleshooting).

2. `docker-compose.yml`: a `grafana` service and its volume; the load balancer waits for it:
   ```yaml
     lb:
       # ...
       depends_on:
         # ...
         grafana:
           condition: service_healthy

     # (new service)
     grafana:
       image: grafana/grafana:13.1.10
       environment:
         GF_SECURITY_ADMIN_USER: admin
         # No default on purpose (like the other passwords): a missing value stops "docker compose".
         # Grafana only reads it when it creates its database (first start): changing it later in .env
         # does not change the password stored in the grafanadata volume.
         GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_ADMIN_PASSWORD:?set GRAFANA_ADMIN_PASSWORD in .env (see .env.example)}
         GF_USERS_ALLOW_SIGN_UP: "false"
         # No phone-home: no usage report, no update check.
         GF_ANALYTICS_REPORTING_ENABLED: "false"
         GF_ANALYTICS_CHECK_FOR_UPDATES: "false"
         # The address people type; used in the links Grafana builds. Add the port if LB_HOST_PORT is not 80.
         GF_SERVER_ROOT_URL: http://grafana.localhost:${LB_HOST_PORT:-80}/
       volumes:
         - ./monitoring/grafana/provisioning:/etc/grafana/provisioning:ro
         - grafanadata:/var/lib/grafana
       networks:
         - private
       healthcheck:
         test: ["CMD", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:3000/api/health"]
         interval: 10s
         timeout: 3s
         retries: 5
         start_period: 20s

   volumes:
     # ...
     grafanadata:
   ```
   | Line | What it does | If you change or remove it |
   |---|---|---|
   | `image: grafana/grafana:13.1.10` | Pinned version of the official image. | `latest` would change under you. |
   | `GF_SECURITY_ADMIN_USER` / `GF_SECURITY_ADMIN_PASSWORD` | Grafana reads any setting from an environment variable named `GF_<SECTION>_<KEY>`. These two create the administrator at first start. `${GRAFANA_ADMIN_PASSWORD:?...}` takes the value from `.env` and **refuses to start** if it is missing. | A password written in this file would be committed to git: never. |
   | `GF_USERS_ALLOW_SIGN_UP: "false"` | Nobody can create an account from the login page. | Default is already off for most setups; it is explicit here. |
   | `GF_ANALYTICS_*` | No usage reports and no update check sent to Grafana Labs. | Left on, the container tries to contact the Internet. |
   | `GF_SERVER_ROOT_URL` | The address a person types. Grafana uses it in the links it builds (login redirects, shared links). | Wrong host or port: links and redirects lead to a wrong address. |
   | `./monitoring/grafana/provisioning:/etc/grafana/provisioning:ro` | The provisioning folder, read-only: Grafana reads `datasources/*.yml` at start. | Without it you must create the datasource by hand after each re-creation. |
   | `grafanadata:/var/lib/grafana` | Grafana's database lives in a named volume, so users and dashboards survive a restart. | Without it everything Grafana stores is lost at each re-creation (the provisioned parts come back anyway). |
   | `networks: - private` | Private network only, like Prometheus: no published port. It can reach `prometheus:9090`. | |
   | `healthcheck` on `/api/health` | Grafana's own "alive and its database works" URL. | |

3. `monitoring/grafana/provisioning/datasources/prometheus.yml`: the datasource:
   ```yaml
   # Grafana reads this folder at start and creates what it describes ("provisioning"): the datasource
   # exists without anyone clicking in the web page, and a re-created Grafana gets it back.
   apiVersion: 1

   datasources:
     - name: Prometheus
       uid: prometheus              # a fixed id: dashboards (steps 33 and 34) refer to the datasource by it
       type: prometheus
       access: proxy                # the Grafana SERVER calls Prometheus (the browser never does)
       url: http://prometheus:9090  # the Docker DNS name of the Prometheus container, private network
       isDefault: true
       editable: false              # the web page cannot change it: the file is the source of truth
       jsonData:
         timeInterval: 5s           # the scrape interval of prometheus.yml, so rate() windows make sense
   ```
   | Line | What it does | If you change or remove it |
   |---|---|---|
   | `apiVersion: 1` | The version of the provisioning file format. | |
   | `uid: prometheus` | A **fixed identifier**. Dashboards refer to a datasource by it, so a re-created Grafana keeps them working. Without it Grafana invents a random one. | A dashboard that names an unknown `uid` shows "datasource not found". |
   | `type: prometheus` | Which kind of datasource (which query editor and API to use). | |
   | `access: proxy` | The Grafana **server** sends the queries to Prometheus; the browser only talks to Grafana. | `direct` would make the browser call `http://prometheus:9090`, a name it cannot resolve (Prometheus is on a private network). |
   | `url: http://prometheus:9090` | Where Prometheus is: its Docker DNS name and port, resolved inside the private network. | A wrong name: the datasource test fails with a connection error. |
   | `isDefault: true` | The datasource used when a panel does not name one. | |
   | `editable: false` | The web page cannot modify it ("Provisioned data source"): the file is the only source of truth. | `true` lets someone change it by hand, and the change is lost or overwritten at the next start. |
   | `timeInterval: 5s` | Tells Grafana the data points are 5 s apart (the scrape interval of step 30), so it picks sensible `rate()` windows. | |

4. `lb/nginx.conf`: the host name `grafana.localhost`, in the same style as `prometheus.localhost` (step 30):
   ```nginx
       # The dashboards, same trick: Grafana has no published port, the load balancer is the door.
       upstream grafana {
           zone grafana 64k;
           resolver 127.0.0.11 valid=5s;
           server grafana:3000 resolve;
       }

       # Requests for the host name grafana.localhost show Grafana.
       server {
           listen 80;
           server_name grafana.localhost;

           location / {
               proxy_pass http://grafana;
               proxy_set_header Host $host;
           }

           # Grafana Live (a few live-updating features) uses a WebSocket, which needs these two headers.
           location /api/live/ {
               proxy_pass http://grafana;
               proxy_http_version 1.1;
               proxy_set_header Upgrade $http_upgrade;
               proxy_set_header Connection "upgrade";
               proxy_set_header Host $host;
           }
       }
   ```
   The second `location` is for **WebSockets** (a connection that stays open and lets Grafana push live updates): the two `Upgrade`/`Connection` headers are what a proxy must pass for the connection to be "upgraded" from HTTP.

**Start it.** `docker compose up -d --wait grafana` creates the container (the `lb` container is not re-created because only its mounted `nginx.conf` changed, so reload it):
```bash
docker compose up -d --wait grafana
docker compose exec -T lb nginx -t
docker compose exec -T lb nginx -s reload
docker compose ps grafana --format '{{.Name}} {{.Status}} {{.Ports}}'
```
```text
 Container aws-local-lab-grafana-1 Starting
 Container aws-local-lab-grafana-1 Started
 Container aws-local-lab-grafana-1 Waiting
 Container aws-local-lab-grafana-1 Healthy
nginx: configuration file /etc/nginx/nginx.conf test is successful
aws-local-lab-grafana-1 Up 14 seconds (healthy)
```
(The last lines of each command. Before the variable was in `.env`, **every** `docker compose` command stopped with: `error while interpolating services.grafana.environment.GF_SECURITY_ADMIN_PASSWORD: required variable GRAFANA_ADMIN_PASSWORD is missing a value: set GRAFANA_ADMIN_PASSWORD in .env (see .env.example)`. That is the "no default" rule at work.) `docker compose ps grafana --format '{{.Ports}}'` shows `3000/tcp` only: the port exists inside the container, nothing is published on your machine.

**Check 1 — the step's check: login works.** How to test a login **without writing the password anywhere**: the password is already in the container's own environment, so the test runs *inside* the Grafana container and reads it there; it is never typed, printed or saved. The requests go **through the load balancer** with the `Host` header of `grafana.localhost`, the same routing a browser uses. `G` is a shell function that runs a command in the container:
```bash
G() { docker compose exec -T grafana sh -c "$1"; }
G "curl -s -H 'Host: grafana.localhost' http://lb/api/health"
G "curl -s -o /dev/null -w '  GET /login -> HTTP %{http_code}\n' -H 'Host: grafana.localhost' http://lb/login"
G "curl -s -o /dev/null -w '  no credentials  -> HTTP %{http_code}\n' -H 'Host: grafana.localhost' http://lb/api/datasources"
G "curl -s -o /dev/null -w '  wrong password  -> HTTP %{http_code}\n' -u admin:wrong-password -H 'Host: grafana.localhost' http://lb/api/datasources"
G "curl -s -o /dev/null -w '  right password  -> HTTP %{http_code}\n' -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" -H 'Host: grafana.localhost' http://lb/api/datasources"
```
```text
{
  "database": "ok",
  "version": "13.1.10",
  "commit": "e73817f6c01fdd37962487f49792f3cbfd1d15a5"
}
  GET /login -> HTTP 200
  no credentials  -> HTTP 401
  wrong password  -> HTTP 401
  right password  -> HTTP 200
```
(`-u user:password` is HTTP "basic" authentication; `\$GF_SECURITY_ADMIN_PASSWORD` is expanded by the shell **inside the container**.) **What it shows:** Grafana runs (`version 13.1.10`, its database `ok`), the login page is served through the load balancer, and the API **refuses** a request with no credentials or a wrong password (`401`) and **accepts** the right one (`200`). In a browser, open `http://grafana.localhost:8088/` (browsers such as Chrome resolve `*.localhost` to your machine; use your own `LB_HOST_PORT`), log in as `admin` with the password of your `.env`.

**Check 2 — the datasource exists, was provisioned, and is green.** Still inside the container:
```bash
G "curl -s -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" http://127.0.0.1:3000/api/datasources"        # then Python prints some fields
G "curl -s -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" http://127.0.0.1:3000/api/datasources/uid/prometheus/health"
G "curl -s -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" 'http://127.0.0.1:3000/api/datasources/proxy/uid/prometheus/api/v1/query?query=count(up==1)'"
```
```text
{'name': 'Prometheus', 'uid': 'prometheus', 'type': 'prometheus', 'url': 'http://prometheus:9090', 'access': 'proxy', 'isDefault': True, 'readOnly': True}
{"details":{"application":"Prometheus","features":{"rulerApiEnabled":false}},"message":"Successfully queried the Prometheus API.","status":"OK"}
  status: success | count(up == 1) = 5
```
(The first answer is filtered to a few fields by a line of Python; the third is also read by Python: `status` and the value.) **What it shows:** the datasource nobody created by hand is there, with the `uid` of the file and `readOnly: True` (provisioned). Its **health check** answers `"status":"OK"` and `Successfully queried the Prometheus API`: the green tick. And a **real query** sent through Grafana's proxy (`count(up == 1)`) returns **5**: the five healthy targets of Prometheus (3 API replicas, cAdvisor, Prometheus itself) are visible from Grafana.

**Check 3 — what a person sees (screenshots).** A browser (Chromium in the pinned Playwright container) logged in as `admin` and opened the datasource page `/connections/datasources/edit/prometheus`. The password was passed to the browser container through an environment variable read from the Grafana container, not typed or shown, and does not appear in the pictures. (This login needs a few more lines than `scripts/screenshot.sh` offers, so the script used was a one-off, shown in full below rather than added to `scripts/`.) First the top of the page: a banner **"Provisioned data source: this data source was added by config and cannot be modified using the UI"**, and the URL `http://prometheus:9090` from our file:

![Grafana's page for the Prometheus datasource: a "Provisioned data source" banner and the URL http://prometheus:9090](./images/lab-09/step-32-datasource.png)

Then after pressing **Test**: the green box **"Successfully queried the Prometheus API"**:

![The same page after the Test button: a green box saying "Successfully queried the Prometheus API"](./images/lab-09/step-32-test-ok.png)

The one-off script (`gshot.py`; Playwright, Python; it reads the password from the environment variable `GF_PASS`, which the command below fills from the Grafana container without printing it):
```python
import os
import socket

from playwright.sync_api import sync_playwright

host = "grafana.localhost"
base = "http://grafana.localhost:8088"
with sync_playwright() as p:
    b = p.chromium.launch(args=[f"--host-resolver-rules=MAP {host} {socket.gethostbyname(host)}"])
    page = b.new_page(viewport={"width": 1280, "height": 800})
    page.goto(base + "/login", wait_until="load", timeout=45000)
    page.get_by_label("Email or username").fill("admin")
    page.get_by_label("Password", exact=False).first.fill(os.environ["GF_PASS"])
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(lambda u: "/login" not in u, timeout=30000)
    page.goto(base + "/connections/datasources/edit/prometheus", wait_until="load", timeout=45000)
    page.wait_for_timeout(2500)
    # picture 1: the top of the page: a provisioned (read-only) datasource and its URL
    page.screenshot(path="/out/step-32-datasource.png", clip={"x": 0, "y": 0, "width": 1280, "height": 640})
    btn = page.get_by_role("button", name="Save & test")
    if btn.count() == 0:
        btn = page.get_by_role("button", name="Test")
    btn.first.click()
    banner = page.get_by_text("Successfully queried the Prometheus API").first
    banner.wait_for(timeout=30000)
    banner.scroll_into_view_if_needed()
    page.evaluate("window.scrollBy(0, 300)")
    page.wait_for_timeout(700)
    # picture 2: the green result of the test
    page.screenshot(path="/out/step-32-test-ok.png")
    print("title:", page.title())
    b.close()
```
```bash
export MSYS_NO_PATHCONV=1                        # Git Bash on Windows
OUT="$(pwd -W)/docs/labs/images/lab-09"           # on Linux or macOS: OUT="$(pwd)/docs/labs/images/lab-09"
export GF_PASS="$(docker compose exec -T grafana printenv GF_SECURITY_ADMIN_PASSWORD | tr -d '\r\n')"
docker run --rm -i -e GF_PASS --add-host grafana.localhost:host-gateway -v "$OUT:/out" mcr.microsoft.com/playwright/python:v1.65.2-noble \
  sh -c 'pip install -q --disable-pip-version-check --root-user-action=ignore --break-system-packages "playwright==1.65.2" >/dev/null 2>&1 && python -' < gshot.py
unset GF_PASS
```
(`-e GF_PASS` passes the variable to the container without writing its value on the command line; `--add-host grafana.localhost:host-gateway` lets the browser container reach the load balancer on your machine; `-v "$OUT:/out"` is where the two pictures are written; `-i` and `< gshot.py` feed the script to Python.)

**Regression check — the whole suite:**
```bash
make test
```
```text
02_failover: all checks passed
02_load_balancing: all checks passed
03_network_isolation: all checks passed
04_persistence: all checks passed
05_cache: all checks passed
06_storage: all checks passed
07_async: all checks passed
```
(The summaries only; the exit code of `make` was 0.)

**What just happened:**
- A fourth service of the monitoring stack joined: **Grafana**, behind the load balancer under its own host name, **on the private network with no published port**, protected by a password that comes from `.env`.
- The datasource is **provisioned**: it exists because a file says so, is read-only in the web page, and would come back identically after `docker compose down -v` and `up`. Dashboards (steps 33 and 34) will use the same mechanism.
- **Not done:** no dashboards yet; no alerting; one administrator account only. The password protects the login page, but traffic to `grafana.localhost` is plain HTTP (the HTTPS listener of step 28 applies to the default host only), acceptable on `127.0.0.1`, not for anything beyond it.

### Step 33 — The first dashboard: request rate, latency and errors
**Why:** Grafana can already reach Prometheus (step 32), but an empty Grafana shows nothing. A **dashboard** is a saved set of **panels**, each panel being one query drawn as a graph. This one answers the three questions that matter for any web service, sometimes called the "RED" signals:
- **Rate**: how many requests per second arrive?
- **Errors**: what share of them fail?
- **Duration**: how long do they take, for the slow ones too?

It is the lab's **CloudWatch dashboard**. And like the datasource, it is **provisioned**: the dashboard is a JSON file in the repository, loaded by Grafana at start, so it can be reviewed, versioned and rebuilt exactly.

**The three queries (PromQL), explained once.** `http_requests_total` and `http_request_duration_seconds` are the metrics of step 29; Prometheus (step 30) stores them with the label `job="api"`.
1. **Rate by route:** `sum by (path) (rate(http_requests_total{job="api"}[1m]))`. A counter only grows, so `rate(...[1m])` converts it into **speed**: the average increase **per second** over the last minute, for each replica separately. `sum by (path)` then **adds the replicas up**, keeping one line per route.
2. **p95 latency:** `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="api"}[1m])))`. The histogram stores, for each bucket `le` ("less than or equal"), a counter of requests that were that fast. Take the rate of each bucket, add the replicas up **keeping `le`**, and `histogram_quantile(0.95, ...)` finds the duration under which 95 % of requests fall.
3. **Error rate:** `(sum(rate(http_requests_total{job="api",status=~"5.."}[1m])) or vector(0)) / sum(rate(http_requests_total{job="api"}[1m]))`. The numerator is the speed of **5xx** answers (`status=~"5.."` is a regular expression: a 5 followed by any two characters); the denominator is the speed of **all** requests; the result is a share between 0 and 1, shown as a percentage. `or vector(0)` replaces "no series at all" (no error happened, so no 5xx series exists) with a `0`, so the line stays at 0 % instead of disappearing.

**Do it.** Three files (plus the plan tick).

1. `docker-compose.yml`: one more read-only mount in the `grafana` service, next to the provisioning folder:
   ```yaml
     grafana:
       # ...
       volumes:
         - ./monitoring/grafana/provisioning:/etc/grafana/provisioning:ro
         # The dashboards themselves (JSON files); the provider in provisioning/dashboards/ points here.
         - ./monitoring/grafana/dashboards:/var/lib/grafana/dashboards:ro
         - grafanadata:/var/lib/grafana
   ```
2. `monitoring/grafana/provisioning/dashboards/dashboards.yml`: the **provider**, which tells Grafana where to find dashboard files:
   ```yaml
   # Tells Grafana to load every dashboard file of a folder, at start and every 30 seconds after.
   apiVersion: 1

   providers:
     - name: lab
       folder: Lab                  # the folder of the dashboards in Grafana's menu
       type: file
       disableDeletion: true        # if a file is removed, keep its dashboard in Grafana
       allowUiUpdates: false        # nor save changes to them: the files are the source of truth
       updateIntervalSeconds: 30    # re-read the folder this often
       options:
         path: /var/lib/grafana/dashboards   # inside the container: the folder mounted in docker-compose.yml
   ```
   | Line | What it does | If you change or remove it |
   |---|---|---|
   | `providers: - name: lab` | One source of dashboards, called `lab`. | |
   | `folder: Lab` | The folder in which the dashboards appear in Grafana's menu. | |
   | `type: file` | The dashboards are JSON files on disk. | |
   | `disableDeletion: true` | If a dashboard's file is later **removed**, the dashboard stays in Grafana's database instead of being deleted with it. | `false`: Grafana deletes the dashboard when its file disappears. (Grafana's documented meaning; not tested here.) |
   | `allowUiUpdates: false` | A person cannot save changes made in the web page over the file. | `true` makes the page the source of truth and the file a starting point: drift between the two. |
   | `updateIntervalSeconds: 30` | Re-read the folder every 30 s: an edited file is picked up without a restart. | |
   | `options.path` | The folder **inside the container**, where compose mounted `./monitoring/grafana/dashboards`. | A wrong path: Grafana starts but loads no dashboard. |

3. `monitoring/grafana/dashboards/lab-api.json`: the dashboard itself. A Grafana dashboard is one JSON document; this is the **whole** file (it was written with a small generator script at first, but the repository keeps only this JSON, which is the source of truth):
   ```json
   {
     "uid": "lab-api",
     "title": "Lab - API",
     "description": "Request rate, p95 latency and error rate of the API replicas (steps 29 to 33).",
     "tags": [
       "lab"
     ],
     "schemaVersion": 39,
     "editable": false,
     "refresh": "5s",
     "time": {
       "from": "now-15m",
       "to": "now"
     },
     "panels": [
       {
         "id": 1,
         "type": "timeseries",
         "title": "Requests per second, by route",
         "description": "rate() turns the counter http_requests_total into a speed; sum adds the replicas up.",
         "datasource": {
           "type": "prometheus",
           "uid": "prometheus"
         },
         "gridPos": {
           "h": 9,
           "w": 12,
           "x": 0,
           "y": 0
         },
         "fieldConfig": {
           "defaults": {
             "unit": "reqps",
             "custom": {
               "fillOpacity": 10,
               "showPoints": "never"
             }
           },
           "overrides": []
         },
         "targets": [
           {
             "datasource": {
               "type": "prometheus",
               "uid": "prometheus"
             },
             "expr": "sum by (path) (rate(http_requests_total{job=\"api\"}[1m]))",
             "legendFormat": "{{path}}",
             "refId": "A"
           }
         ]
       },
       {
         "id": 2,
         "type": "timeseries",
         "title": "Latency p95",
         "description": "95 % of requests were faster than this (histogram_quantile on the histogram buckets).",
         "datasource": {
           "type": "prometheus",
           "uid": "prometheus"
         },
         "gridPos": {
           "h": 9,
           "w": 12,
           "x": 12,
           "y": 0
         },
         "fieldConfig": {
           "defaults": {
             "unit": "s",
             "custom": {
               "fillOpacity": 10,
               "showPoints": "never"
             }
           },
           "overrides": []
         },
         "targets": [
           {
             "datasource": {
               "type": "prometheus",
               "uid": "prometheus"
             },
             "expr": "histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job=\"api\"}[1m])))",
             "legendFormat": "p95",
             "refId": "A"
           }
         ]
       },
       {
         "id": 3,
         "type": "timeseries",
         "title": "Error rate (5xx answers / all requests)",
         "description": "0 % is the goal. 'or vector(0)' makes it 0 instead of 'no data' when no error happened.",
         "datasource": {
           "type": "prometheus",
           "uid": "prometheus"
         },
         "gridPos": {
           "h": 9,
           "w": 24,
           "x": 0,
           "y": 9
         },
         "fieldConfig": {
           "defaults": {
             "unit": "percentunit",
             "custom": {
               "fillOpacity": 10,
               "showPoints": "never"
             },
             "min": 0
           },
           "overrides": []
         },
         "targets": [
           {
             "datasource": {
               "type": "prometheus",
               "uid": "prometheus"
             },
             "expr": "(sum(rate(http_requests_total{job=\"api\",status=~\"5..\"}[1m])) or vector(0)) / sum(rate(http_requests_total{job=\"api\"}[1m]))",
             "legendFormat": "5xx share",
             "refId": "A"
           }
         ]
       }
     ]
   }
   ```
   | Part | What it does | If you change or remove it |
   |---|---|---|
   | `"uid": "lab-api"` | The fixed identifier: the dashboard's address is `/d/lab-api/...` and it stays the same after every re-creation. | Without it Grafana invents a random one. |
   | `"editable": false`, `"refresh": "5s"` | The page does not offer to edit the panels; the dashboard re-queries every 5 s. | |
   | `"time": {"from": "now-15m", "to": "now"}` | The window shown by default: the last 15 minutes. | |
   | `"schemaVersion": 39` | The version of the JSON format. Grafana migrates old versions to its own on loading. | |
   | `"type": "timeseries"` | The panel kind: a line graph over time. | |
   | `"gridPos": {"h": 9, "w": 12, "x": 0, "y": 0}` | Position and size on a 24-column grid: width `w`, height `h`, column `x`, row `y`. Panels 1 and 2 share the first row (12 columns each), panel 3 takes the whole second row (24). | |
   | `"datasource": {"type": "prometheus", "uid": "prometheus"}` | Which datasource answers: the provisioned one of step 32, **by its fixed uid**. | A different uid: the panel says "datasource not found". |
   | `targets[].expr` | The PromQL query (the three above). | |
   | `targets[].legendFormat` | The name of each line: `{{path}}` takes the label's value. | Without it the legend shows the whole label set. |
   | `fieldConfig.defaults.unit` | How numbers are written: `reqps` (requests per second), `s` (seconds, shown as ms below one second), `percentunit` (0.05 shown as 5 %). | Without a unit the axis shows bare numbers. |

**Start it.** Recreate Grafana (the compose file changed) and look at what it loaded:
```bash
docker compose up -d --wait grafana
docker compose logs grafana --no-log-prefix | grep -i "provision.*dashboard"
```
```text
 Container aws-local-lab-grafana-1 Started
 Container aws-local-lab-grafana-1 Waiting
 Container aws-local-lab-grafana-1 Healthy
logger=provisioning.dashboard t=2026-11-23T13:49:03.198374903Z level=info msg="finished to provision dashboards"
```
(Grafana's admin password stays valid: it lives in the `grafanadata` volume, which the re-creation keeps.)

**Check 1 — Grafana knows the dashboard, and it is read-only.** As in step 32, the calls run **inside** the Grafana container, so the password stays in the container's environment (`G` runs a command there):
```bash
G() { docker compose exec -T grafana sh -c "$1"; }
G "curl -s -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" 'http://127.0.0.1:3000/api/search?type=dash-db'"
G "curl -s -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" http://127.0.0.1:3000/api/dashboards/uid/lab-api"
G "curl -s -o /dev/null -w '  DELETE /api/dashboards/uid/lab-api -> HTTP %{http_code}\n' -X DELETE -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" http://127.0.0.1:3000/api/dashboards/uid/lab-api"
```
```text
{'title': 'Lab - API', 'uid': 'lab-api', 'folderTitle': 'Lab', 'tags': ['lab']}
  provisioned: True | provisionedExternalId: lab-api.json | canSave: True
  panel 1 - Requests per second, by route | sum by (path) (rate(http_requests_total{job="api"}[1m]))
  panel 2 - Latency p95 | histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="api"}[1m])))
  panel 3 - Error rate (5xx answers / all requests) | (sum(rate(http_requests_total{job="api",status=~"5.."}[1m])) or vector...
  DELETE /api/dashboards/uid/lab-api -> HTTP 400
```
(The first two answers are reduced to a few fields by a line of Python each, which reads the JSON from the pipe (`... | python -c "..."`); the long queries are cut for width:
```python
# for the search answer
import sys, json
for d in json.load(sys.stdin):
    print({k: d.get(k) for k in ('title', 'uid', 'folderTitle', 'tags')})
# for the dashboard answer
import sys, json
d = json.load(sys.stdin)
print('  provisioned:', d['meta'].get('provisioned'), '| provisionedExternalId:', d['meta'].get('provisionedExternalId'), '| canSave:', d['meta'].get('canSave'))
for p in d['dashboard']['panels']:
    print('  panel', p['id'], '-', p['title'], '|', p['targets'][0]['expr'][:70] + ('...' if len(p['targets'][0]['expr']) > 70 else ''))
```
) **What it shows:** the dashboard is in the folder `Lab`, **`provisioned: True`** from the file `lab-api.json`, with its three panels (`canSave: True` only says that this user has the right to save dashboards in general; I did not try to save over this one). A request to **delete** it through the API is refused (`400`): Grafana does not delete provisioned dashboards through its API or web page. (I did not test whether `disableDeletion: false` changes that: Grafana documents the flag as deciding what happens when the **file** is removed.) I also saw the 30-second reload at work: a first, longer version of the file (four panels, 247 lines) had been loaded, I replaced it with this shorter one without restarting Grafana, and the next look at the API showed three panels.

**Check 2 — traffic, including a failure.** A graph of a quiet system is a flat line, so the next script sends about 100 seconds of mixed requests through the load balancer, and **stops Postgres from second 40 to second 52**, so that the routes that need the database answer `500`:
```bash
#!/usr/bin/env bash
# Run it from the project folder. About 100 seconds of mixed traffic through the load balancer. Between second 40 and 52 Postgres is stopped,
# so the routes that need the database answer 500: that is what the error-rate panel is for.
U=http://127.0.0.1:8088
start=$(date +%s)
stopped=0; restarted=0
while [ $(( $(date +%s) - start )) -lt 100 ]; do
  t=$(( $(date +%s) - start ))
  if [ $t -ge 40 ] && [ $stopped -eq 0 ]; then docker compose stop postgres >/dev/null 2>&1; stopped=1; fi
  if [ $t -ge 52 ] && [ $restarted -eq 0 ]; then docker compose start postgres >/dev/null 2>&1; restarted=1; fi
  for p in /health /whoami /health /notes /notes/999999 /health /whoami; do curl -s -o /dev/null -m 5 $U$p; done
  curl -s -o /dev/null -m 5 -X POST $U/health
  sleep 0.3
done
echo "traffic finished"
```
(Each loop turn sends seven `GET`s and one `POST /health`, which answers `405`; `curl -m 5` gives up after 5 s; `$(( ... ))` is shell arithmetic on the clock.) Right after it, the three panel queries asked through Grafana's own datasource proxy (the helper `Q` sends a query to the endpoint `/api/datasources/proxy/uid/prometheus/api/v1/query` of Grafana, with the credentials of the container, and prints one line per series; `G` is the helper of Check 1):
```bash
Q() { G "curl -s -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" -G 'http://127.0.0.1:3000/api/datasources/proxy/uid/prometheus/api/v1/query' --data-urlencode 'query=$1'" | python -c "
import sys, json
d = json.load(sys.stdin)['data']['result']
for r in sorted(d, key=lambda r: str(r['metric'])):
    m = {k: v for k, v in r['metric'].items() if k not in ('__name__',)}
    print('  ', m if m else '', '=>', round(float(r['value'][1]), 5))
if not d: print('   (no result)')"; }
Q 'sum by (path) (rate(http_requests_total{job="api"}[1m]))'      # panel 1; the same call for each query
```:
```text
panel 1 (now):
   {'path': '/health'} => 5.21828
   {'path': '/notes'} => 1.2182
   {'path': '/notes/{note_id}'} => 1.2182
   {'path': '/whoami'} => 2.41823
panel 2 (now):
    => 0.00478
panel 3 (now):
    => 0.00361
the 5xx seen during the Postgres outage (increase over the last 5 minutes):
   {'path': '/notes', 'status': '500'} => 9.82712
   {'path': '/notes/{note_id}', 'status': '500'} => 10.90573
```
**What each says:** the request rates are proportional to the script (per turn: `/health` three times, plus the `POST /health` that answers `405` and carries the same `path` label, so four calls for `/health`; `/whoami` twice; `/notes` and `/notes/{note_id}` once each; hence about 5.2, 2.4, 1.2 and 1.2 requests per second, the Compose health checks adding a little to `/health`). The **p95 latency** is **4.78 ms**. The **error rate** is 0.36 % at that moment, still decaying after the outage (the one-minute window slides every second, so a value read a few seconds earlier or later, such as the 2 to 3 % visible in the screenshot at 13:52:00, is different); and the last query counts about **10 answers `500` on each of the two database routes** during the outage (the `/notes` list and the single-note route). Not `/health` and `/whoami`, which do not touch the database.

**Check 3 — the screenshot (the step's check).** The dashboard in a real browser, logged in as `admin` (the same one-off Playwright script as in step 32, pointed at `/d/lab-api/lab-api?orgId=1&from=now-6m&to=now&kiosk`, where `kiosk` hides the menus), a few seconds after the script ended:

![The Lab - API dashboard: requests per second by route rising to about 6 req/s, p95 latency near 4.8 ms, and an error-rate spike of about 5 % during the Postgres outage](./images/lab-09/step-33-dashboard.png)

Reading it from left to right: **requests per second** are low (the 10-second health checks of Compose, which call `/health`) until 13:50:20, then climb to 6 req/s for `/health` while the other routes follow; **p95 latency** is flat at about **4.75 ms** and rises by about a tenth of a millisecond under load; the **error rate** is exactly 0 % until 13:51:00, jumps to **5 %** when Postgres stops, decays as the successful requests dilute it and returns to 0 when the database is back. Three panels, three real behaviours of the system.

**Why is p95 "4.75 ms" and almost flat?** Not a coincidence: the histogram's finest bucket is `le="0.005"` (5 ms), and almost every request here finishes in less than that (a few do not: the result is 4.78 ms, not exactly 4.75 ms). `histogram_quantile` knows only the buckets, so it **interpolates inside the first bucket** (from 0 to 5 ms) and returns 95 % of its width: **4.75 ms**, whatever the real time of 0.7 ms or 3 ms. The result is correct to the precision of the buckets and no better: a histogram **cannot show differences smaller than its smallest bucket**. To see them, create the histogram with finer buckets (an exercise).

**Regression check — the whole suite:**
```bash
make test
```
```text
02_failover: all checks passed
02_load_balancing: all checks passed
03_network_isolation: all checks passed
04_persistence: all checks passed
05_cache: all checks passed
06_storage: all checks passed
07_async: all checks passed
```
The first run of the suite ended with `02_failover: FAILED` (`only 59 of 60 requests succeeded with one replica dead`), the known intermittent failure of [Lab 02](./02-load-balancing.md); `bash tests/02_failover.sh` alone, five seconds later, passed (`60 of 60`), and the other six scripts passed in the first run. (The block above shows the six plus the re-run of that script, with exit code 0 for each.)

**What just happened:**
- The metrics collected since step 29 are now **visible**: a dashboard loaded from a file shows the rate, the 95th-percentile latency and the 5xx share of the three replicas **added up**, refreshed every 5 seconds.
- You saw monitoring do its job: a deliberate failure (Postgres stopped for 12 s) is **visible** as a spike in the error panel and in the `500` counts per route, and its **end** is visible too. That is exactly what a CloudWatch alarm would watch.
- The dashboard is **configuration as code**: the JSON is in git, Grafana re-reads it every 30 s, the web page can neither edit nor delete it.
- **Not done:** CPU and memory panels (step 34); no alert rules; a latency histogram whose smallest bucket (5 ms) is coarser than this API's real latency.

### Step 34 — The second dashboard: CPU and memory of each container
**Why:** the dashboard of step 33 says how the **application** behaves (requests, latency, errors). When something is slow, the next question is "is a **machine** short of CPU or memory?". The metrics are already there (cAdvisor, step 31, scraped by Prometheus); this step only draws them. It is the lab's **Container Insights** dashboard. And it shows the payoff of provisioning: **adding a dashboard is adding one file**. Nothing else changes: not the compose file, not Grafana's configuration. The provider of step 33 watches the folder.

**The two queries, explained.** Both use the cAdvisor metrics, filtered to this project's containers with the Compose label (cAdvisor sees every container of the Docker VM, step 31):
1. **CPU in cores:** `label_replace(sum by (name) (rate(container_cpu_usage_seconds_total{container_label_com_docker_compose_project="aws-local-lab"}[1m])), "container", "$1", "name", "aws-local-lab-(.*)")`. The metric is a **counter of CPU seconds** consumed since the container started. Its `rate()` is "CPU seconds used per second", which **is the number of cores in use**: 0.5 = half a core, 2 = two full cores. `sum by (name)` merges the series cAdvisor keeps per CPU core into one per container.
2. **Memory:** `label_replace(sum by (name) (container_memory_working_set_bytes{...}), ...)`: a **gauge** (no `rate()`): the memory each container really holds now, in bytes; Grafana's unit `bytes` shows it as MiB.

`label_replace(v, "container", "$1", "name", "aws-local-lab-(.*)")` is only cosmetics: it copies the part of the `name` label that follows `aws-local-lab-` into a new label `container`, so that the legend shows `api-1` instead of `aws-local-lab-api-1`.

**Do it.** One file (plus the plan tick): `monitoring/grafana/dashboards/lab-containers.json`. Same structure as the file of step 33; this is the whole file:
```json
{
  "uid": "lab-containers",
  "title": "Lab - Containers",
  "description": "CPU and memory of each container of the lab, from cAdvisor (steps 31 and 34).",
  "tags": [
    "lab"
  ],
  "schemaVersion": 39,
  "editable": false,
  "refresh": "5s",
  "time": {
    "from": "now-15m",
    "to": "now"
  },
  "panels": [
    {
      "id": 1,
      "type": "timeseries",
      "title": "CPU per container (cores)",
      "description": "rate() of the counter of CPU seconds = CPU seconds used per second = cores in use. 0.5 means half a core.",
      "datasource": {
        "type": "prometheus",
        "uid": "prometheus"
      },
      "gridPos": {
        "h": 16,
        "w": 12,
        "x": 0,
        "y": 0
      },
      "fieldConfig": {
        "defaults": {
          "unit": "short",
          "min": 0,
          "custom": {
            "fillOpacity": 8,
            "showPoints": "never"
          }
        },
        "overrides": []
      },
      "options": {
        "legend": {
          "displayMode": "table",
          "placement": "right",
          "calcs": [
            "lastNotNull"
          ],
          "sortBy": "Last *",
          "sortDesc": true
        }
      },
      "targets": [
        {
          "datasource": {
            "type": "prometheus",
            "uid": "prometheus"
          },
          "expr": "label_replace(sum by (name) (rate(container_cpu_usage_seconds_total{container_label_com_docker_compose_project=\"aws-local-lab\"}[1m])), \"container\", \"$1\", \"name\", \"aws-local-lab-(.*)\")",
          "legendFormat": "{{container}}",
          "refId": "A"
        }
      ]
    },
    {
      "id": 2,
      "type": "timeseries",
      "title": "Memory per container (working set)",
      "description": "The memory each container really holds now (container_memory_working_set_bytes).",
      "datasource": {
        "type": "prometheus",
        "uid": "prometheus"
      },
      "gridPos": {
        "h": 16,
        "w": 12,
        "x": 12,
        "y": 0
      },
      "fieldConfig": {
        "defaults": {
          "unit": "bytes",
          "min": 0,
          "custom": {
            "fillOpacity": 8,
            "showPoints": "never"
          }
        },
        "overrides": []
      },
      "options": {
        "legend": {
          "displayMode": "table",
          "placement": "right",
          "calcs": [
            "lastNotNull"
          ],
          "sortBy": "Last *",
          "sortDesc": true
        }
      },
      "targets": [
        {
          "datasource": {
            "type": "prometheus",
            "uid": "prometheus"
          },
          "expr": "label_replace(sum by (name) (container_memory_working_set_bytes{container_label_com_docker_compose_project=\"aws-local-lab\"}), \"container\", \"$1\", \"name\", \"aws-local-lab-(.*)\")",
          "legendFormat": "{{container}}",
          "refId": "A"
        }
      ]
    }
  ]
}
```
| Part | What it does | If you change or remove it |
|---|---|---|
| `"uid": "lab-containers"`, `"title"` | The identity of the dashboard; its address is `/d/lab-containers/...`. | A different uid changes the address and any link to it; the title is only the name in the menu. |
| `fieldConfig.defaults.unit`: `short` and `bytes` | `short` writes plain numbers (cores); `bytes` writes `94.0 MiB`, `463 MiB`. | Without a unit the memory axis would show 98,566,144. |
| `"min": 0` | The vertical axis starts at 0, so a small change is not exaggerated. | Without it Grafana may start the axis near the lowest value and a 0.02-core wobble would look like a spike. |
| `options.legend` with `"displayMode": "table"`, `"placement": "right"`, `"calcs": ["lastNotNull"]`, `"sortBy": "Last *"`, `"sortDesc": true` | The legend becomes a table at the right of the graph with the **last value** of each line, **biggest first**: you read the heaviest container at the top. | The default list legend does not show values, and with 12 lines it hides some. |
| `"gridPos": {"h": 16, "w": 12, ...}` | Each panel is half the width (12 of 24 columns) and 16 rows high: tall enough for 12 legend rows. | At `h: 11` (my first try) the legend table showed only four of the twelve containers: see Troubleshooting. |
| `legendFormat: "{{container}}"` | The legend text is the `container` label made by `label_replace`. | Without it the legend repeats the long label set. |

**No restart needed.** The provider of step 33 re-reads the folder every 30 seconds, so Grafana found the new file on its own:
```bash
G() { docker compose exec -T grafana sh -c "$1"; }
G "curl -s -u \"admin:\$GF_SECURITY_ADMIN_PASSWORD\" 'http://127.0.0.1:3000/api/search?type=dash-db'"     # then a few lines of Python
```
```text
{'title': 'Lab - API', 'uid': 'lab-api', 'folderTitle': 'Lab'}
{'title': 'Lab - Containers', 'uid': 'lab-containers', 'folderTitle': 'Lab'}
```
(I wrote the file, waited about 40 seconds, and asked: both dashboards are listed, in the folder `Lab`. The Python is the same short loop as in step 33.)

**Check 1 — traffic to make the graphs move.** A quiet lab gives flat lines, so about 60 seconds of requests, ten at a time, through the load balancer to the route that reads the database (a modest load: starting `curl` processes is slow on Windows):
```bash
end=$(( $(date +%s) + 60 ))
while [ $(date +%s) -lt $end ]; do
  seq 1 100 | xargs -P 10 -I{} curl -s -o /dev/null -m 5 http://127.0.0.1:8088/notes
done
```
(`seq 1 100 | xargs -P 10 -I{} curl ...` runs 100 `curl`s, 10 in parallel; the `while` repeats it until 60 s have passed. Run it from any folder.) Right after the load, the two panel queries, asked through Grafana's datasource proxy: `Q` is the helper defined in step 33 (it uses the `G` helper of step 33's Check 1), and the project label is put in a variable to keep the lines short:
```bash
P='container_label_com_docker_compose_project="aws-local-lab"'
Q "label_replace(sum by (name) (rate(container_cpu_usage_seconds_total{$P}[1m])), \"container\", \"\$1\", \"name\", \"aws-local-lab-(.*)\")"
Q "label_replace(sum by (name) (container_memory_working_set_bytes{$P}), \"container\", \"\$1\", \"name\", \"aws-local-lab-(.*)\") / 1024 / 1024"
```
```text
panel 1 (CPU, cores):
   {'container': 'api-1', 'name': 'aws-local-lab-api-1'} => 0.0814
   {'container': 'api-2', 'name': 'aws-local-lab-api-2'} => 0.08695
   {'container': 'api-3', 'name': 'aws-local-lab-api-3'} => 0.06835
   {'container': 'cadvisor-1', 'name': 'aws-local-lab-cadvisor-1'} => 0.01212
   {'container': 'frontend-1', 'name': 'aws-local-lab-frontend-1'} => 0.00261
   {'container': 'grafana-1', 'name': 'aws-local-lab-grafana-1'} => 0.02465
   {'container': 'lb-1', 'name': 'aws-local-lab-lb-1'} => 0.02671
   {'container': 'postgres-1', 'name': 'aws-local-lab-postgres-1'} => 0.02653
   {'container': 'prometheus-1', 'name': 'aws-local-lab-prometheus-1'} => 0.01468
   {'container': 'redis-1', 'name': 'aws-local-lab-redis-1'} => 0.00406
   {'container': 's3-1', 'name': 'aws-local-lab-s3-1'} => 0.00654
   {'container': 'worker-1', 'name': 'aws-local-lab-worker-1'} => 0.00018
panel 2 (memory, MiB):
   {'container': 'api-1', 'name': 'aws-local-lab-api-1'} => 94.02734
   {'container': 'api-2', 'name': 'aws-local-lab-api-2'} => 94.00391
   {'container': 'api-3', 'name': 'aws-local-lab-api-3'} => 93.90625
   {'container': 'cadvisor-1', 'name': 'aws-local-lab-cadvisor-1'} => 22.91406
   {'container': 'frontend-1', 'name': 'aws-local-lab-frontend-1'} => 13.44922
   {'container': 'grafana-1', 'name': 'aws-local-lab-grafana-1'} => 332.42969
   {'container': 'lb-1', 'name': 'aws-local-lab-lb-1'} => 15.01562
   {'container': 'postgres-1', 'name': 'aws-local-lab-postgres-1'} => 29.78516
   {'container': 'prometheus-1', 'name': 'aws-local-lab-prometheus-1'} => 82.53516
   {'container': 'redis-1', 'name': 'aws-local-lab-redis-1'} => 3.92969
   {'container': 's3-1', 'name': 'aws-local-lab-s3-1'} => 150.75781
   {'container': 'worker-1', 'name': 'aws-local-lab-worker-1'} => 50.99609
```
(For the second one I divided the query by 1024 twice, to print MiB.) **What each says:** the three API replicas are the busiest during the load, at **0.07 to 0.09 cores** each (a few percent of a processor), with the load balancer and the database next; the worker, with nothing to do, uses 0.0002. In memory, the three API replicas hold **94 MiB** each (the Python process with FastAPI and the libraries), the object store 151 MiB, Prometheus 83 MiB, Redis only 4 MiB, and **Grafana 332 MiB, the heaviest**.

**Check 2 — the step's check: the panels are populated (screenshot).** The dashboard in a real browser, logged in as `admin` (the one-off script of step 32, pointed at `/d/lab-containers/lab-containers?orgId=1&from=now-6m&to=now&kiosk`):

![The Lab - Containers dashboard: CPU per container in cores, with a peak of about 0.09 cores on the three api containers during the load, and memory per container, Grafana the largest at about 460 MiB, then s3 and the api containers at about 94 MiB; each panel has a legend table sorted by value](./images/lab-09/step-34-containers.png)

The **CPU** panel is quiet (about 0.02 to 0.03 cores for the API replicas, health checks and scrapes only), then **peaks at 0.09 cores** when the load arrives and falls back. The **memory** panel is flat for every container except one line: **Grafana grows from about 200 MiB to 463 MiB** in the six minutes shown, in steps. It is probably my own browser sessions (the screenshot scripts log in and open dashboards), but I did not verify it or investigate the growth; it is a good example of what this dashboard is for: **you notice what you did not expect**.

**Regression check — the whole suite:**
```bash
make test
```
```text
02_failover: all checks passed
02_load_balancing: all checks passed
03_network_isolation: all checks passed
04_persistence: all checks passed
05_cache: all checks passed
06_storage: all checks passed
07_async: all checks passed
```
(The summaries only; the exit code of `make` was 0 on this run.)

**What just happened:**
- A **second dashboard** appeared by adding **one file**: provisioning makes dashboards cheap, reviewable and identical on every machine.
- The lab can now tell **application symptoms** (step 33: errors, latency) from **resource symptoms** (step 34: CPU, memory), the two views an operator alternates between.
- You also saw a limit of the data: the numbers are **per container**, for the **whole Docker VM**, with no CPU or memory **limit** to compare them with (the containers have none, see [AWS 03](../courses/aws/03-compute.md)). On ECS the same panel would draw the **utilisation as a percentage of the task's size**.
- **Not done:** alert rules (a CloudWatch alarm would fire on "memory above 80 % of the limit"); network panels (cAdvisor already exports `container_network_*`, an exercise); log panels (step 35).

## 5–11. To be completed at the end of Lab 09
Verify, Troubleshooting, Going to real AWS, Clean up, Check your understanding, Exercises and Further reading are written when the lab ends (step 35). The problems met so far:

| Symptom | Cause | Fix |
|---|---|---|
| `curl http://localhost:8088/metrics` shows different numbers each time, and `/health` counts look too low | The load balancer sends each request to **one** of 3 replicas; each replica only counts the requests it served. | Normal. Read one replica with `docker compose exec -T --index N api python -c "..."`, or wait for Prometheus (step 30), which adds them up. |
| The `/health` total is higher than the number of `curl` calls you made | Compose's container health checks (each replica's own, and the load balancer's, which goes through the load balancer) call `/health` every few seconds. | Normal. Count a route nobody else calls (such as `/whoami`) when you need exact numbers. |
| `scripts/screenshot.sh` of `http://prometheus.localhost:8088/targets` fails with `Page.goto: Timeout 30000ms exceeded` | The Prometheus page keeps a streaming request open (`/api/v1/notifications/live`), so the script's wait for "network idle" never ends. Found by listing the requests still pending after the page loaded. | `SHOT_WAIT_UNTIL=load bash scripts/screenshot.sh ...` (added in step 30). |
| `promtool: error: path 'C:/prometheus.yml' does not exist` | Git Bash rewrites the container path `/c/prometheus.yml` (mounted with `-v ...:/c`) into a Windows path. | `export MSYS_NO_PATHCONV=1`, and a mount point that does not look like a drive (`/cfg`). |
| `http://prometheus.localhost:8088/` is not served after `docker compose up -d` | `lb` was not re-created (only its mounted `nginx.conf` changed), so it still runs the old configuration. | `docker compose exec -T lb nginx -s reload`. |
| `sum(http_requests_total{...})` is larger than the number of requests you sent | Counters count since each replica started, and the tests had already sent traffic. | Use `rate(...)` or `increase(...[5m])` to look at a period, not the raw counter. |
| `docker pull gcr.io/cadvisor/cadvisor:v0.60.6` → `not found` (also `v0.61.1`) | The official image has moved: recent versions are published on GitHub's registry, while the old Google registry only has older tags (`v0.55.1` exists there, `v0.53.0` does not). Found by testing the tags with `docker manifest inspect`. | Use `ghcr.io/google/cadvisor:v0.60.6`. |
| `docker run --entrypoint /usr/bin/cadvisor ... -help` fails with `OCI runtime create failed ... unable to start container process` (Git Bash on Windows) | Git Bash rewrites the container path `/usr/bin/cadvisor` into a Windows path. | `export MSYS_NO_PATHCONV=1` first. (cAdvisor's help flag is `-help`; Go programs usually accept `--help` too.) |
| `container_cpu_usage_seconds_total` returns series of containers that are not part of the lab | cAdvisor sees every container of the Docker Desktop VM, including those of other projects. | Filter on the Compose labels: `{container_label_com_docker_compose_project="aws-local-lab"}`. |
| `docker compose kill -s HUP prometheus` prints `Killing` / `Killed` | Compose's word for sending a signal. Prometheus keeps running and reloads its configuration (see its log: `Loading configuration file`). | Nothing to fix. `docker compose restart prometheus` also works, but restarts the process. |
| Prometheus log at the first start: `Error refreshing DNS targets ... could not resolve "api"` | Prometheus started before the `api` replicas were reachable by name. It retries every `refresh_interval` and the targets appear once DNS answers. | Wait a few seconds. Compose could also make Prometheus depend on `api`. |
| `make test` ends with `07_async: FAILED` once (job status `none`), then passes alone and on a second run | Not found. Seen once right after the whole stack had been re-created; this lab's first requests after a restart are known to be fragile. | Run `make test` again; if it returns, look at `docker compose logs api worker redis` right away. |
| Every `docker compose ...` command stops with `required variable GRAFANA_ADMIN_PASSWORD is missing a value` | The compose file demands the variable (no default on purpose) and `.env` does not have it yet. Compose reads it for **every** command, even `ps`. | Add `GRAFANA_ADMIN_PASSWORD=<your local value>` to `.env` (see `.env.example`). |
| After changing `GRAFANA_ADMIN_PASSWORD` in `.env`, the old password still works and the new one does not | Grafana reads the variable only when it creates its database, at the first start; the password is then stored in the `grafanadata` volume. (From Grafana's documentation; not tested here.) | Change it in Grafana's profile page, or delete the volume (`docker compose down`, `docker volume rm aws-local-lab_grafanadata`) to start from the variable again: this loses what Grafana stored by hand. |
| In a screenshot of the datasource page the green "Successfully queried" box is cut off at the bottom | The page is long and the result appears below the visible part, after pressing Test. | Scroll the box into view before the picture (`scroll_into_view_if_needed()`), as done for `step-32-test-ok.png`. |
| The p95 panel is almost a flat line at about 4.75 ms | The finest histogram bucket is 5 ms and every request is faster: `histogram_quantile` interpolates inside that bucket (95 % of 5 ms = 4.75 ms). | Expected. For finer resolution create the histogram with smaller buckets (exercise). |
| The dashboard shows an older version of the JSON, or no panel, right after editing the file | Grafana re-reads the dashboards folder every 30 s (`updateIntervalSeconds`). | Wait 30 s and refresh the page, or restart Grafana (`docker compose up -d grafana`). |
| `DELETE /api/dashboards/uid/lab-api` answers `400` | The dashboard is provisioned: Grafana does not delete provisioned dashboards through its API. | Expected. To remove it for good, delete its file; with `disableDeletion: true` it then stays in the database, with `false` Grafana deletes it at the next reload (documented behaviour, not tested here). |
| The error-rate panel shows "No data" while nothing fails (reasoning: not tested here) | With no 5xx answer at all there is no series to divide: the numerator is empty. | The query ends the numerator with `or vector(0)`, which makes it `0`. |
| The first version of the dashboard file had 247 lines (four panels, extra options) | Too big for one step. | Slimmed down to the three panels of the plan (129 lines); the status-code panel is an exercise. |
| In the CPU or memory panel the legend table shows only 4 of the 12 containers | The panel is too short for the table: the legend scrolls inside it. (First version: panels 11 rows high, legend below the graph.) | Make the panels taller (`"h": 16`) and put the legend at the right, sorted by the last value (`"sortBy"`, `"sortDesc"`). |
| A new dashboard file does not appear at once | The provider re-reads the folder every 30 s (`updateIntervalSeconds`). | Wait up to 30 s (it appeared within about 40 s here), or restart Grafana. |
| The memory of the Grafana container keeps growing (about 200 to 463 MiB in six minutes) | Not investigated. Probably the browser sessions opened by the screenshot scripts; Grafana also caches data. | Watch it on the panel; restart Grafana if it matters (`docker compose restart grafana`). |
| `02_failover` fails with `59 of 60` in `make test` | The known intermittent failure of Lab 02 (unrelated to the metrics). | Run it again: `bash tests/02_failover.sh`. |
