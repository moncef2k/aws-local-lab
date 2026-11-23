# AWS 03 — Compute: EC2, ECS, Fargate and EKS

> **Course:** [AWS](./README.md)  ·  **Time:** ~45 min  ·  **Needs:** [Docker 01](../docker/01-images-and-containers.md) (what a container is) and [AWS 01](./01-regions-and-azs.md) help
> **Used in the labs:** [Lab 01](../../labs/01-containers.md) (container vs virtual machine, "Going to real AWS"), then every lab that runs a service; **EKS** returns in the Kubernetes phase

*This module never touches a real AWS account. The experiments run containers with limits on your own Docker engine: the same kernel features that ECS and Fargate use to enforce a task's CPU and memory.*

## What you will learn
- Explain the difference between a **virtual machine** and a **container**, and why that decides what you pay and manage.
- Name the AWS ways to run code (**EC2, ECS, Fargate, EKS, Lambda**) and choose between them for a service like this lab's API.
- Map a `docker-compose.yml` service to an ECS **task definition** and **service**.
- See, on your machine, how CPU and memory **limits** are applied to a container, and what happens when a program exceeds its memory.

## Words you need
| Word | Plain-words meaning |
|---|---|
| **Virtual machine (VM)** | A **whole computer simulated by software**: its own operating system and kernel, started by a *hypervisor* on a real server. Boots in tens of seconds to minutes. |
| **Container** | A **normal process** on a host, put in a box by the kernel: it sees only its own files, network and process list, and may be limited in CPU and memory. It **shares the host's kernel**, so it starts in about a second and weighs far less than a VM. |
| **Image** | The frozen, read-only package (files plus start command) from which containers are started ([Docker 01](../docker/01-images-and-containers.md)). |
| **Host / node** | The machine (physical or virtual) that runs containers. In an orchestrator: one machine of the **cluster**. |
| **Orchestrator** | Software that decides **which node runs which container**, restarts failed ones, and keeps the wanted number running (ECS, Kubernetes). |
| **Cluster** | A group of nodes managed together. |
| **vCPU** | A virtual CPU: roughly one hardware thread. "0.5 vCPU" means half of a thread's time. |
| **Instance type** | The size of an EC2 machine: for example `t3.micro` (2 vCPU, 1 GiB) up to machines with hundreds of vCPUs. |
| **AMI** | *Amazon Machine Image*: the disk image from which an EC2 instance starts (the VM equivalent of a container image). |
| **Serverless** | You give AWS the code or container, **not a machine**: no server to patch or size, billed by use. |
| **Task definition (ECS)** | The recipe of one or more containers that run together: image, CPU, memory, ports, environment variables, role. |
| **Task** | One running copy of a task definition. |
| **Service (ECS)** | "Keep N tasks of this definition running, behind this load balancer." Replaces a task that dies. |
| **Kubernetes / EKS** | Kubernetes is an open-source orchestrator; **EKS** is AWS's managed Kubernetes (AWS runs the control plane, you run or rent the worker nodes). |
| **Lambda** | Runs a **function** in response to an event, for up to 15 minutes, billed per request and per millisecond of use. |
| **Kernel** | The core of the operating system: it runs the processes, manages memory and the network. All containers of a host use the same one. |
| **Namespaces and cgroups** | Two kernel features that build a container: **namespaces** give a process its own view (its own files, network, process list); **cgroups** limit and count what it uses (CPU, memory). |
| **Swap** | Disk space used as extra, much slower memory when RAM is full. |
| **ALB, VPC, Region** | **ALB**: the load balancer of [Lab 02](../../labs/02-load-balancing.md). **VPC**: your private network in AWS ([AWS 04](./04-vpc.md)). **Region**: a geographic area of AWS ([AWS 01](./01-regions-and-azs.md)). |
| **OOM kill** | *Out of memory kill*: the kernel stops a process (exit code 137) because its container tried to use more memory than its limit. |

## The idea
**Everyday analogy.** Housing. A **virtual machine** is a **flat** in a building: its own walls, front door, plumbing and meter (its own operating system), rented as a whole, even if you only use one room. A **container** is **a room with a lock** inside a big shared house: the plumbing and heating belong to the house (the shared kernel), so setting up is fast and cheap, but you must trust the house. **EC2** is renting flats and running everything inside them yourself. **ECS on EC2** is renting flats and letting a **concierge** (ECS) decide which room goes where. **Fargate** is a **hotel**: you say "one room with this much space", the hotel finds it, and you never see the building. **EKS** is the same hotel run by a different concierge, **Kubernetes**, whose rules are an open standard (you can take your way of working to another hotel). **Lambda** is a **taxi**: you do not rent anything, you pay for each ride.

**Precisely.**

| Option | You provide | AWS manages | You pay for | Good for |
|---|---|---|---|---|
| **EC2** | An AMI and everything on it (patches, runtime, scaling) | The physical host | Instance-hours, whether busy or idle | Full control; special hardware (GPU); lift-and-shift of an old server |
| **ECS on EC2** | A container image + a cluster of EC2 instances to run it on | Placement and restarts of containers | The instances | Many containers, packed tightly on instances you control |
| **ECS on Fargate** | A container image + CPU and memory per task | The machines, entirely | vCPU-seconds and GB-seconds **of running tasks** | A web service like this lab's API with no servers to run |
| **EKS** | Kubernetes manifests; worker nodes (EC2) or Fargate | The Kubernetes control plane | A fixed fee for the control plane, plus the workers | Teams that know Kubernetes, or need its ecosystem and portability |
| **Lambda** | A function (or a small container image) | Everything | Requests and execution time | Short, event-driven work; irregular traffic |

```mermaid
flowchart TB
  subgraph vm["Virtual machines: one kernel PER VM"]
    hw1["Server hardware"] --> hv["Hypervisor"]
    hv --> g1["VM 1: guest OS + kernel"] --> a1["app"]
    hv --> g2["VM 2: guest OS + kernel"] --> a2["app"]
  end
  subgraph ct["Containers: ONE kernel, shared"]
    hw2["Server (or one VM)"] --> k["Host OS + kernel"]
    k --> c1["container 1 (process)"]
    k --> c2["container 2 (process)"]
    k --> c3["container 3 (process)"]
  end
```

**How a limit is enforced.** The kernel keeps, for every container, a **cgroup** (control group, [Lab 09, step 31](../../labs/09-monitoring.md)) with two ceilings: **memory** (a number of bytes: beyond it the kernel kills a process of the group) and **CPU** (a *quota* of microseconds of CPU time in each *period*: 50,000 out of 100,000 means half a CPU, and the process is **paused** for the rest of each period). On **Fargate**, ECS sets these two numbers from the task-level `cpu` and `memory` of your task definition (`memory` is the hard limit; ECS-on-EC2 also has a softer `memoryReservation`, and its container-level `cpu` is a relative weight, not a cap). That is why a Fargate task definition **must** state them: they are both the reservation and the cap.

**The lab, mapped to ECS.** Compose is a small orchestrator on one machine:

| `docker-compose.yml` | ECS / Fargate |
|---|---|
| `image: aws-local-lab-api:0.1.0` (built from `./api`) | the image in **ECR** (the registry), named in the task definition |
| a service such as `api`, with `environment`, `healthcheck`, `depends_on` | a **task definition** (containers, env, health check) |
| `deploy.replicas: 3` | the **desired count** of an ECS **service** |
| the `lb` Nginx container | an **ALB** in front of the service (target group, [Lab 02](../../labs/02-load-balancing.md)) |
| `networks: private` | the VPC subnets and **security groups** ([Lab 03](../../labs/03-networking.md)) |
| `.env` and `${S3_ACCESS_KEY}` | Secrets Manager / SSM Parameter Store, and a **task role** instead of keys ([AWS 02](./02-iam.md)) |
| `docker compose up -d` | `aws ecs update-service` / a deployment (rolling update) |

## The code, line by line
A trimmed **ECS task definition** for the lab's API (an illustration: the lab does not use it). Compare it with the `api` service of `docker-compose.yml`:

```json
{
  "family": "lab-api",
  "requiresCompatibilities": ["FARGATE"],
  "networkMode": "awsvpc",
  "cpu": "256",
  "memory": "512",
  "taskRoleArn": "arn:aws:iam::123456789012:role/lab-api-task",
  "executionRoleArn": "arn:aws:iam::123456789012:role/lab-ecs-execution",
  "containerDefinitions": [{
    "name": "api",
    "image": "123456789012.dkr.ecr.eu-west-3.amazonaws.com/lab-api:0.1.0",
    "portMappings": [{"containerPort": 8000}],
    "environment": [{"name": "CACHE_TTL_SECONDS", "value": "60"}],
    "secrets": [{"name": "S3_SECRET_KEY", "valueFrom": "arn:aws:secretsmanager:eu-west-3:123456789012:secret:lab/s3"}],
    "healthCheck": {"command": ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')\""]}
  }]
}
```

| Line | What it does | If you change or remove it |
|---|---|---|
| `"requiresCompatibilities": ["FARGATE"]` | Run on Fargate (AWS-managed machines). The other value is `EC2`. | `EC2` needs a cluster of instances to exist. |
| `"networkMode": "awsvpc"` | Each task gets its **own network interface** and IP address in your VPC subnet, so security groups apply to the task itself. | Required for Fargate. |
| `"cpu": "256"`, `"memory": "512"` | The task's size: 256 CPU units = 0.25 vCPU, 512 MiB. Fargate accepts only certain pairs. These become the cgroup limits of the experiments below. | Too small and the task is **OOM-killed** (exit 137); too big and you pay for unused capacity. |
| `"taskRoleArn"` | The IAM **role** the program receives (temporary credentials, [AWS 02](./02-iam.md)): no access key in the image. | Without a role the SDK finds no credentials. |
| `"executionRoleArn"` | A second role, used by **ECS itself** (not by your program) to pull the image from ECR, fetch the `secrets` and write the logs, before the program starts. | Without it a task that uses ECR or Secrets Manager fails to start. |
| `"image": "...ecr..."` | The image, in AWS's registry (**ECR**), in the same Region. | A tag such as `latest` hides which version runs: pin it, as the lab does. |
| `"environment"` / `"secrets"` | Plain settings, and values fetched from Secrets Manager at start (compose's `.env`). | Passwords in `environment` are visible in the console. |
| `"healthCheck"` | The command ECS runs inside the container; failing it replaces the task. The same Python one-liner as the compose healthcheck. | Without it ECS only knows whether the process is alive, not whether it works. |

## The commands
| Command / flag | Meaning |
|---|---|
| `docker top CONTAINER -o pid,user,args` | List the processes of a container as the **host** sees them: it is an ordinary process. |
| `docker stats --no-stream --format '...' NAMES` | One reading of the CPU and memory use of containers (`--no-stream`: once, not a live display). The "limit" after the `/` is the whole VM's memory when none was set. |
| `docker run --rm --memory 64m --cpus 0.5 IMAGE ...` | Run with limits: at most 64 MiB of memory and half a CPU. `--rm` deletes the container at the end. |
| `--memory-swap 64m` | The total of memory plus swap allowed: equal to `--memory`, so the container cannot hide behind swap. |
| `cat /sys/fs/cgroup/memory.max` and `cpu.max` | The two kernel files that hold the limits (cgroup v2), read from **inside** the container. `cpu.max` is `quota period`. |
| `docker run --name N ...` then `docker inspect N --format '{{.State.OOMKilled}}'` | Keep the stopped container (a name, no `--rm`) so that its final state can be read: `true` if the kernel killed it for memory. |
| `docker rm N` | Delete that stopped container. |
| `date +%s%N` | The time in nanoseconds; the difference before and after a command is its duration. |

## Hands-on
Six small experiments (images `alpine:3.24` and `python:3.12.16-slim-trixie`; throw-away containers; nothing is changed in the lab). Run these commands one after the other:

```bash
docker top aws-local-lab-redis-1 -o pid,user,args
docker stats --no-stream --format '{{.Name}}: cpu {{.CPUPerc}}, memory {{.MemUsage}}' aws-local-lab-redis-1 aws-local-lab-api-1 aws-local-lab-s3-1
docker run --rm --memory 64m --cpus 0.5 alpine:3.24 sh -c 'echo "memory.max = $(cat /sys/fs/cgroup/memory.max)   cpu.max = $(cat /sys/fs/cgroup/cpu.max)"'
docker run --name oom-demo --memory 64m --memory-swap 64m python:3.12.16-slim-trixie python -c "x = bytearray(200 * 1024 * 1024); print('allocated 200 MB')"; echo "exit code: $?"
docker inspect oom-demo --format '{{.State.OOMKilled}}'; docker rm oom-demo
# a program that tries to use a full core for 4 seconds, without and with a limit
CPU='import time
t0 = time.time(); c0 = time.process_time()
while time.time() - t0 < 4:
    pass
print("wall time %.1f s, CPU time used %.1f s" % (time.time() - t0, time.process_time() - c0))'
docker run --rm python:3.12.16-slim-trixie python -c "$CPU"
docker run --rm --cpus 0.5 python:3.12.16-slim-trixie python -c "$CPU"
for i in 1 2 3; do s=$(date +%s%N); docker run --rm alpine:3.24 true; e=$(date +%s%N); echo "docker run alpine true: $(( (e - s) / 1000000 )) ms"; done
```
(On Git Bash for Windows, start with `export MSYS_NO_PATHCONV=1` so that `/sys/...` is not rewritten.) The real output of my run (the `==` titles are `echo` lines that I added between the experiments; they are not part of the commands above):

```text
== 1. a container is a process (here Redis, as the host sees it)
  PID                 USER                COMMAND
  72924               root                redis-server *:6379
== 2. what the lab's containers use now, and the limit they have (none set: the limit shown is the whole VM)
aws-local-lab-redis-1: cpu 0.19%, memory 4.176MiB / 15.27GiB
aws-local-lab-api-1: cpu 0.16%, memory 89.73MiB / 15.27GiB
aws-local-lab-s3-1: cpu 0.30%, memory 135.1MiB / 15.27GiB
== 3. a container with limits: what the kernel was told (memory 64 MB, CPU 0.5)
  memory.max = 67108864   cpu.max = 50000 100000   (quota and period, in microseconds)
== 4. the same program with 64 MB asked for 200 MB
  exit code: 137
  OOMKilled: true
== 5. CPU limit: a program that tries to use a full core for 4 seconds
  with no limit:
  wall time 4.0 s, CPU time used 4.0 s
  with --cpus 0.5:
  wall time 4.0 s, CPU time used 2.0 s
== 6. how fast does a container start? (image already pulled)
  docker run alpine true: 957 ms
  docker run alpine true: 971 ms
  docker run alpine true: 950 ms
```
**How to read it:**
1. **A container is a process.** The host lists Redis as a single process with its command, `redis-server *:6379`, owned by `root` in this image. There is no guest operating system: only the box around the process.
2. **The lab's containers have no limit.** The "limit" column shows `15.27GiB`, the memory of the whole Docker Desktop VM: any container of the lab could use all of it. Usage is small (Redis 4 MiB, the API 90 MiB, the object store 135 MiB). On Fargate you must state the size of each task.
3. **The limits are two numbers in the kernel.** `--memory 64m` became `memory.max = 67108864` (64 × 1024 × 1024 bytes), and `--cpus 0.5` became `cpu.max = 50000 100000`: 50,000 µs of CPU in every 100,000 µs period, that is half a CPU.
4. **Exceeding memory kills the program.** The program asked for 200 MiB inside a 64 MiB box: no `allocated` message, **exit code 137** (128 + signal 9, "killed"), and Docker's flag **`OOMKilled: true`**. In ECS the same event appears as a task stopped with "OutOfMemoryError: Container killed due to memory usage" and the service starts a replacement.
5. **The CPU limit steals time, not work.** Both runs lasted 4.0 s of wall clock. Without a limit the program used **4.0 s of CPU**; with `--cpus 0.5` only **2.0 s**: the kernel **paused** it for half of every period. A task sized too small is slow, not broken.
6. **A container starts in about a second**: 950 ms for `docker run alpine true` (create, start, run, stop, delete; the image already pulled). Starting an EC2 virtual machine takes tens of seconds to minutes (not measured here: it needs a real account).

## What if…?
**…the lab's containers had the limits of experiment 4?** Giving the API a 64 MiB limit would be below the 90 MiB it uses now (experiment 2): it would be OOM-killed repeatedly, and `restart` policies or an ECS service would restart it again and again: a **crash loop**. This is why sizing comes from **measuring** first (the memory panel of [Lab 09](../../labs/09-monitoring.md), step 34) and adding a margin. (This is reasoning from the numbers above; the lab's API was not restarted with that limit.)

## In short
1. A **VM** has its own operating system (heavy, minutes to boot); a **container** is a process in a kernel-enforced box that **shares the host's kernel** (light, about a second).
2. AWS options: **EC2** (you manage machines), **ECS** (an orchestrator for containers, on EC2 or on **Fargate**, where you manage no machine), **EKS** (managed Kubernetes), **Lambda** (functions). A compose service maps to an ECS **task definition**, `replicas` to the service's desired count.
3. CPU and memory **limits** are cgroup numbers: over the memory limit the process is **killed** (exit 137, `OOMKilled`); over the CPU limit it is **paused** and slower. Fargate makes you state them.

## Check your understanding
1. What does a container share with the host that a virtual machine does not?
2. For this lab's API (stateless HTTP service, three replicas), which AWS option would you pick to avoid managing servers, and why?
3. What does exit code 137 with `OOMKilled: true` mean, and what should you check first?
4. Both CPU runs in the experiment lasted 4.0 s of wall clock. Why did the limited one use only 2.0 s of CPU?
5. Which element of an ECS task definition corresponds to `deploy.replicas: 3` in compose? Hint: it is not in the task definition.

<details><summary>Answers</summary>

1. The **kernel**. A VM has its own guest operating system and kernel; containers are processes of the host's kernel, isolated by namespaces and limited by cgroups.
2. ECS on **Fargate** behind an ALB: the API is stateless and containerised, Fargate removes the machines to patch and size, and the ALB spreads requests, as Nginx does in the lab. (EKS would also work but adds Kubernetes to learn and a control-plane fee.)
3. The process was killed because it exceeded the memory limit of its container (128 + 9). Check the task's `memory` against the measured usage (the working set) and look for a leak or a spike; raise the limit or fix the program.
4. `--cpus 0.5` gives the container a quota of 50,000 µs of CPU per 100,000 µs period. The program runs for half of each period and is paused for the other half, so in 4 s of real time it gets 2 s of CPU.
5. The **desired count** of the ECS **service**, which is a separate object from the task definition: the definition says *what* to run, the service says *how many* and behind which load balancer.

</details>

## Official documentation
- [What is Amazon EC2?](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html) and [instance types](https://aws.amazon.com/ec2/instance-types/)
- [What is Amazon ECS?](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/Welcome.html), [task definitions](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definitions.html) and [AWS Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/AWS_Fargate.html)
- [What is Amazon EKS?](https://docs.aws.amazon.com/eks/latest/userguide/what-is-eks.html) and [AWS Lambda](https://docs.aws.amazon.com/lambda/latest/dg/welcome.html)
- [Docker: resource constraints](https://docs.docker.com/engine/containers/resource_constraints/) (`--memory`, `--cpus`) and the [Linux cgroup v2 documentation](https://docs.kernel.org/admin-guide/cgroup-v2.html)

## Where you use this in the project
- [Lab 01](../../labs/01-containers.md): the first container and the container-versus-VM theory; the "Going to real AWS" section of every lab names the ECS/Fargate equivalent.
- [Lab 02](../../labs/02-load-balancing.md): `deploy.replicas: 3` behind Nginx is an ECS service of three tasks behind an ALB; [Lab 09, step 31](../../labs/09-monitoring.md): cAdvisor reads the same cgroup numbers that the experiments above set.
- The Kubernetes phase of the plan (k3d, then EKS in "Going to real AWS"): [AWS 04 - VPC](./04-vpc.md) and AWS 05 - ELB (not written yet) complete the picture.
