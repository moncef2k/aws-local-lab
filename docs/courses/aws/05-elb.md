# AWS 05 — ELB: ALB, target groups, health checks

> **Course:** [AWS](./README.md)  ·  **Time:** ~45 min  ·  **Needs:** [Nginx 01](../nginx/01-web-server-and-reverse-proxy.md) (what a reverse proxy is) and [AWS 01](./01-regions-and-azs.md) help
> **Used in the labs:** [Lab 02](../../labs/02-load-balancing.md) (the Nginx load balancer, the stand-in of an ALB), and every lab that adds a host name or a path rule to it

*This module never touches a real AWS account. The tour below runs on the lab's own load balancer (Nginx), which does the same job as an ALB with fewer features; what it lacks is said where it matters.*

## What you will learn
- Say what **Elastic Load Balancing** is, and tell **ALB**, **NLB** and **GWLB** apart.
- Describe an ALB's parts: **listener**, **rules**, **target group**, **targets**, **health check**.
- Read a configuration as listener rules: **host-based** and **path-based** routing, redirects.
- See how a load balancer reacts when a target dies, and what an ALB does that Nginx here does not (**active** health checks).
- Map every part of `lb/nginx.conf` to its ALB counterpart.

## Words you need
| Word | Plain-words meaning |
|---|---|
| **Load balancer** | A program or service that receives requests at **one address** and shares them among several servers, skipping the ones that fail. |
| **Target** | One server (an EC2 instance, an IP address, a container, a Lambda function) that receives requests from the load balancer. |
| **Target group** | A named set of targets, with the **protocol and port** to reach them and one **health check**. In the lab: an Nginx `upstream`. |
| **Listener** | The part of the load balancer that **waits for connections** on a port and protocol (HTTP on 80, HTTPS on 443). |
| **Rule** | "If the request looks like this, do that": a **condition** (host name, path, header...) and an **action** (forward to a target group, redirect, send a fixed answer). Rules are checked in order of priority. |
| **Health check** | A request the load balancer sends to each target **by itself**, on a timer, to decide whether it may receive traffic. |
| **Healthy / unhealthy** | A target is marked unhealthy after N failed checks in a row and healthy again after M successful ones. |
| **Layer 7 / Layer 4** | Layer 7: the balancer **understands HTTP** (paths, headers, cookies). Layer 4: it only moves **TCP/UDP** connections, faster, without looking inside. |
| **Host-based routing** | Choosing the target group from the `Host` header: `grafana.localhost` and `api.example.com` can share one load balancer. |
| **Path-based routing** | Choosing it from the URL path: `/assets/*` to one group, `/api/*` to another. |
| **Round robin** | Sending request 1 to target A, request 2 to B, request 3 to C, then A again. |
| **Passive vs active health check** | **Passive**: the balancer watches real requests and notices failures when they happen. **Active**: it sends its own probe requests all the time, even without traffic. |
| **Sticky session** | Sending the same user to the same target (by cookie), when the server keeps state in memory. |
| **Deregistration delay (connection draining)** | When a target is removed, the balancer waits for its running requests to finish (default 300 s) before cutting it off. |
| **TLS termination** | The balancer ends the HTTPS connection and talks plain HTTP to the targets ([Lab 08, step 28](../../labs/08-frontend-cdn.md)). |

## The idea
**Everyday analogy.** The **reception desk** of a clinic with several doctors. Visitors only know the front door and the receptionist (the load balancer). She reads what each visitor needs (*rules*): "dental" goes to corridor A (a target group), "x-ray" to corridor B; within a corridor she sends patients to the doctors in turn (*round robin*). Every few minutes she **phones each doctor's office** to check someone answers (*active health check*); a doctor who does not pick up twice in a row is **taken off the list** until the phone works again. A receptionist who does not phone, and only learns that a doctor is absent when a patient comes back complaining, is a *passive* check.

**Precisely.** **Elastic Load Balancing (ELB)** is the AWS family of managed load balancers, spread over several Availability Zones ([AWS 01](./01-regions-and-azs.md)):

| Type | Layer | Use | Notes |
|---|---|---|---|
| **ALB** (Application) | 7 (HTTP/HTTPS, gRPC, WebSocket) | Web applications and APIs: host/path rules, redirects, TLS, authentication | The one this lab imitates |
| **NLB** (Network) | 4 (TCP, UDP, TLS) | Very high throughput, static IP addresses, non-HTTP protocols | Does not read HTTP |
| **GWLB** (Gateway) | 3 (with tunnels at 4) | Insert security appliances (firewalls) in the traffic path | Specialised |

An ALB is made of a few objects:

```mermaid
flowchart LR
  user((Users)) --> L["Listener :443 (HTTPS, certificate from ACM)"]
  L --> R{"Rules, by priority"}
  R -- "host = grafana.example.com" --> TG3["Target group: grafana"]
  R -- "path = /assets/*" --> TG2["Target group: frontend"]
  R -- "default" --> TG1["Target group: api"]
  TG1 --> t1["target: task 1 (AZ a)"] & t2["target: task 2 (AZ b)"] & t3["target: task 3 (AZ c)"]
  HC["health checks: GET /health every 30 s"] -.-> t1 & t2 & t3
```

**The health check of an ALB** is configured on the target group: the **path** (for example `/health`), the **protocol and port**, the **interval** (default 30 s), the **timeout** (default 5 s), the **healthy threshold** (default 5 successes in a row) and the **unhealthy threshold** (default 2 failures in a row), and the **success codes** (default `200`). A target that fails is **not killed**: it simply stops receiving requests until it passes again (ECS or Auto Scaling may then replace it, [AWS 03](./03-compute.md)). The `/health` route of the lab's API is exactly what such a check would call ([FastAPI 01](../fastapi/01-how-a-web-api-works.md)). *(Defaults as documented at the time of writing; check the pages linked below.)*

**Other settings worth knowing.** The **algorithm** (round robin by default, or *least outstanding requests*); **cross-zone load balancing** (an ALB spreads requests over targets in every zone, always on for ALB); **stickiness** (optional cookie); the **idle timeout** (60 s by default: connections silent longer are closed); the **security group** of the ALB (which clients may connect) and those of the targets (only the ALB may connect to them, [Lab 03](../../labs/03-networking.md)). **Pricing** is an hourly charge per load balancer plus a usage charge in "load balancer capacity units" (new connections, active connections, bytes, rule evaluations): a load balancer is a permanent cost even without traffic (AWS 13, not written yet, will cover costs).

**The lab, mapped to an ALB.**

| In `lb/nginx.conf` | ALB |
|---|---|
| the `lb` container, published on port 8088 | the ALB with its DNS name |
| `listen 80;` and `listen 443 ssl;` | the HTTP and HTTPS **listeners** (with the certificate from ACM) |
| `server_name grafana.localhost;` | a **host-header condition** of a rule |
| `location /assets/ { ... }`, `location = / { ... }` | **path-pattern** conditions |
| `proxy_pass http://api;` | the rule's **forward** action to a target group |
| `upstream api { server api:8000 ...; }` | the **target group** `api` (targets found by DNS, as ECS registers its tasks) |
| `return 301 https://$host:8443$request_uri;` | a **redirect** action (HTTP to HTTPS) |
| `max_fails=1 fail_timeout=10s` (Nginx's defaults) | the **unhealthy threshold**, but **passive**: Nginx (open source) has no probes of its own |
| Docker's own `healthcheck` of each container | what **ECS** checks and uses to replace a task |

## The code, line by line
The target group and the default rules of the lab's load balancer (`lb/nginx.conf`, trimmed):

```nginx
upstream api {                                           # the target group "api"
    zone api 64k;                                        # shared memory: all Nginx workers see the same target list
    resolver 127.0.0.11 valid=5s;                        # Docker's DNS, asked again every 5 s
    server api:8000 resolve max_fails=1 fail_timeout=10s;  # the targets: every address behind the name "api"
}

server {
    listen 80 default_server;                            # the listener, and the rules of the default host
    location = /       { ... proxy_pass http://frontend; }   # rule: exactly "/" goes to the frontend group
    location /assets/  { ... proxy_pass http://frontend; }   # rule: the paths under /assets/
    location /         { proxy_pass http://api; ... }        # default rule: everything else goes to the api group
}
```

| Line | What it does | If you change or remove it |
|---|---|---|
| `upstream api { ... }` | Declares the target group by name; `proxy_pass http://api` refers to it. | Without it there is nothing to forward to. |
| `server api:8000 resolve` | Gives **one name** that Docker's DNS turns into the addresses of all three replicas, and keeps following them: a replica that restarts with a new IP is picked up. ECS does the equivalent by registering and deregistering task IPs in the target group. | Without `resolve` Nginx would look the name up once at start and keep stale addresses. |
| `max_fails=1 fail_timeout=10s` | **Passive health check**: after one failed attempt, the target is left out for 10 s. These two values are Nginx's **defaults**; writing them down makes the behaviour visible. | `max_fails=0` **turns the passive check off**: the dead target stays in the rotation. The lab's `proxy_next_upstream` (below) then still retries the request on another replica, at the price of a failed attempt each time. |
| `listen 80 default_server;` | The listener; `default_server` makes this host the one used when no `server_name` matches (the rule "default"). | |
| `location = /` / `location /assets/` / `location /` | Path rules: Nginx picks the **most specific** match (exact, then longest prefix), where an ALB uses an explicit **priority number** per rule and the first match wins ([Nginx 02](../nginx/02-config-server-location.md)). | Reorder an ALB's priorities and a catch-all rule can hide the specific ones. |

## The commands
| Command / flag | Meaning |
|---|---|
| `bash docs/courses/aws/examples/elb_tour.sh` | The tour script ([`examples/elb_tour.sh`](./examples/elb_tour.sh), 34 lines), run from the project folder with the lab up. |
| `curl -H "Host: grafana.localhost" URL` | Send the request with another **Host header** than the address in the URL: the way to test host-based rules without a DNS entry. |
| `curl -s -o /dev/null -w '%{http_code}' URL` | Print only the status code (`-s` silent, `-o /dev/null` discard the body, `-w` write-out). |
| `-w '%{content_type}'` | Print the `Content-Type` of the answer: tells what kind of backend answered. |
| `docker compose exec -T lb nginx -T` | Run `nginx -T` inside the load balancer: it **tests** the configuration and **prints** it all (`-T`). Piped to `grep` to keep only the listener and rule lines. |
| `sort \| uniq -c` | Group identical lines and count them: how many requests each target answered (a `\|` in a table cell is a plain `|` in your terminal). |
| `docker stop aws-local-lab-api-2` / `docker start ...` | Stop or start one replica, to play "a target fails". |

## Hands-on
The tour has five parts; all of them are real runs on the lab (the `==` titles are `echo` lines of the script):

```bash
bash docs/courses/aws/examples/elb_tour.sh
```
```text
== 1. one entry point, three targets: 30 requests to /whoami
    10 4baaa5f1f46a
    10 79274f3990d4
    10 94a0cb6d7924
== 2. rules on the HOST NAME (same door, same port, different Host header)
  Host: localhost            GET /health       -> HTTP 200  {"status":"ok"}
  Host: grafana.localhost    GET /api/health   -> HTTP 200  {  "database": "ok",  "version": "13.1.10",  "co
  Host: prometheus.localhost GET /-/healthy    -> HTTP 200  Prometheus Server is Healthy.
  Host: s3.localhost         GET /             -> HTTP 403  <?xml version="1.0" encoding="UTF-8"?><Error><Co
== 3. rules on the PATH (host: localhost)
  GET /                        -> HTTP 301, text/html
  GET /assets/app.540efee7.js  -> HTTP 200, application/javascript
  GET /health                  -> HTTP 200, application/json
  GET /notes/999999            -> HTTP 404, application/json
== 4. the listeners and rules, as written in the load balancer's configuration
  upstream api {
  upstream frontend {
  upstream s3 {
  upstream prometheus {
  listen 80;
  server_name prometheus.localhost;
  location / {
  upstream grafana {
  listen 80;
  server_name grafana.localhost;
  location / {
  location /api/live/ {
  listen 80;
  server_name s3.localhost;
  location / {
  listen 80 default_server;
  listen 443 ssl;
  location = / {
  location /assets/ {
  location / {
== 5. a target fails: stop one replica, 30 requests, then who answered
    30 answers with HTTP 200
    15 79274f3990d4
    15 94a0cb6d7924
```
**How to read it:**
1. **Round robin.** 30 requests to `/whoami` (which answers with the container's id) were shared **10, 10, 10** among the three replicas. Another run of the same tour gave 9, 11, 10: the Compose health checks and the monitoring also go through the load balancer and shift the rotation slightly. Round robin is "in turn", not "exactly equal".
2. **Host-based rules.** The same address and port, four `Host` headers, four **different backends**: the application's health route (`{"status":"ok"}`), Grafana's health page (database ok, version 13.1.10), Prometheus (`Prometheus Server is Healthy.`) and the object store (an S3 XML error, `403`, because the request is anonymous). This is an ALB with four host-header rules.
3. **Path-based rules and a redirect.** For the default host, `/assets/...` goes to the frontend container (`application/javascript`), `/health` and `/notes/...` go to the API (`application/json`; the `404` is the API saying "no such note"), and **`/` answers `301`**: since [step 28](../../labs/08-frontend-cdn.md) the page is redirected from HTTP to HTTPS, which is an ALB **redirect action**.
4. **The configuration, read as rules.** The `nginx -T` lines list five target groups (`upstream api`, `frontend`, `s3`, `prometheus`, `grafana`), three named hosts, and for the default host the three path rules in the order the file declares them (`location = /`, `location /assets/`, `location /`), plus the two listeners (`listen 80 default_server`, `listen 443 ssl`).
5. **A target fails.** With `api-2` stopped, **all 30** requests were answered `200`, and the 30 `/whoami` requests that followed were shared **15 / 15** between the two replicas left. The load balancer noticed the dead target and skipped it. Here it did so **passively**: an attempt to reach a stopped replica fails, Nginx retries the request on another one (the directive `proxy_next_upstream`) and leaves the failed one aside for 10 s (`fail_timeout`). (The intermittent `59 of 60` of Lab 02's failover test is a reminder that passive detection can let a request through to a dead target; the cause there was not established.) An ALB would instead **probe** each target every 30 s and take it out after 2 failures, without needing a real request to fail first.

## What if…?
**…the passive check were switched off (`max_fails=0`)?** Round robin would keep sending one request in every three to the stopped replica. In this lab those requests would **not** fail, because `location /` also has `proxy_next_upstream error timeout http_502 http_503 http_504; proxy_next_upstream_tries 3;`: when the connection to a target fails, Nginx retries the same request on another target (for `GET`s and other idempotent methods, not a `POST`). Users would see **extra delay** (a failed attempt before each success) instead of errors, and without that retry directive **a third of the requests would fail**. An ALB without health checks would behave like the second case. (Reasoning from the configuration, not run: the configuration was not changed.)

## In short
1. **ELB** is the managed family of load balancers; the **ALB** (layer 7) has **listeners**, **rules** (host, path, header conditions; forward, redirect or fixed-response actions), **target groups** and **health checks**; the **NLB** works at layer 4.
2. A **health check** (path, interval, thresholds, success codes) decides which targets receive traffic; a failing target is skipped, not destroyed. The lab's Nginx does it **passively** (`max_fails`), an ALB **actively**.
3. `lb/nginx.conf` is an ALB in miniature: `server_name` is a host rule, `location` a path rule, `upstream` a target group, `return 301` a redirect action.

## Check your understanding
1. What are the roles of a listener, a rule and a target group in an ALB?
2. What does a health check do when a target fails it? Does it stop the target?
3. How can one load balancer serve `grafana.localhost` and `localhost` differently? How would you test it with `curl` without changing DNS?
4. What is the difference between a passive and an active health check? Which does the lab's Nginx do?
5. In the tour, why were the 30 requests answered `200` even though a replica was stopped?

<details><summary>Answers</summary>

1. The **listener** waits for connections on a protocol and port (for example HTTPS 443). Its **rules** decide, from the request (host, path, headers), what to do: forward, redirect or answer directly. A **target group** is the set of servers a *forward* action sends the request to, with one health check.
2. It marks the target **unhealthy**: the load balancer stops sending it requests. It does not stop or delete the target (ECS or Auto Scaling may replace it). When the target passes again, it receives traffic again.
3. With **host-based rules**: each rule has a host-header condition and its own target group. Test it with `curl -H "Host: grafana.localhost" http://127.0.0.1:8088/...`: the Host header selects the rule, no DNS entry is needed.
4. A passive check only reacts to failures of real requests; an active check sends its own probe requests on a timer, even when there is no traffic. The lab's Nginx (open source) is **passive** (`max_fails`, `fail_timeout`); an ALB is **active**.
5. The load balancer skipped the stopped target: a request to it fails, Nginx retries another replica and leaves the failed one aside for 10 seconds, so the two remaining replicas answered every request (15 and 15 in the `/whoami` count).

</details>

## Official documentation
- [What is an Application Load Balancer?](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/introduction.html), [listeners and rules](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-listeners.html) and [target groups](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-target-groups.html)
- [Health checks for ALB target groups](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html)
- [Network Load Balancer](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/introduction.html) and [the ELB product comparison](https://aws.amazon.com/elasticloadbalancing/features/)
- [Nginx: `ngx_http_upstream_module`](https://nginx.org/en/docs/http/ngx_http_upstream_module.html) (`max_fails`, `fail_timeout`, `resolve`)

## Where you use this in the project
- [Lab 02](../../labs/02-load-balancing.md): the three replicas behind Nginx, the `upstream`, the passive check, the failover and load-balancing tests.
- [Lab 06](../../labs/06-object-storage.md), [Lab 08](../../labs/08-frontend-cdn.md) and [Lab 09](../../labs/09-monitoring.md): the host-name rules (`s3.localhost`, `prometheus.localhost`, `grafana.localhost`), the path rules for the page and `/assets/`, and the HTTP to HTTPS redirect.
- [Nginx 05 - timeouts, retries and failover](../nginx/05-timeouts-retries-failover.md): the Nginx side of what an ALB's health check does; [AWS 03 - Compute](./03-compute.md): ECS registers its tasks in a target group.
