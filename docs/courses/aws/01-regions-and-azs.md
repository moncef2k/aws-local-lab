# AWS 01 — Regions and Availability Zones

> **Course:** [AWS](./README.md)  ·  **Time:** ~35 min  ·  **Needs:** nothing
> **Used in the labs:** [Lab 00](../../labs/00-setup.md) (what AWS is, what a laptop cannot simulate) and every lab's "Going to real AWS" section

*This module never touches a real AWS account. The experiments use the lab's containers to show what **one** failure domain means; regions and zones themselves cannot be simulated on a laptop.*

## What you will learn
- Say what a **Region**, an **Availability Zone (AZ)** and an **edge location** are, and why AWS is built that way.
- Tell which services are **global**, **regional** or tied to **one AZ**, and why that decides how you design.
- Choose a Region (latency, law, services, price), and explain why data does not leave a Region by itself.
- Explain **high availability** with AZs: what survives when one fails, and what does not.
- See in the lab what "everything in one failure domain" looks like when that domain fails.

## Words you need
| Word | Plain-words meaning |
|---|---|
| **Region** | A **geographic area** where AWS runs a cluster of data centers, with its own name and code (`eu-west-3` is Paris, `us-east-1` is Northern Virginia). Regions are **independent** of each other. |
| **Availability Zone (AZ)** | One or more **data centers** inside a Region with their own power, cooling and network, close enough to talk to each other in a few milliseconds and far enough that one fire or power cut does not hit two. Named by a letter after the Region: `eu-west-3a`, `eu-west-3b`. A Region has at least three. |
| **Failure domain** | Everything that can fail **together** for one cause (a machine, a rack, a data center, an AZ). Good design spreads copies over different failure domains. |
| **High availability (HA)** | The service keeps working when a part fails, because another copy takes over. |
| **Fault tolerance** | HA taken further: the failure is invisible to users. |
| **Latency** | The time a request needs to travel and come back. It grows with distance. |
| **Data residency** | A rule (law or contract) that data must stay in a country or region. |
| **Edge location** | A small AWS site in a big city, closer to users than any Region, used by CloudFront (the CDN) and Route 53 (DNS) to serve cached copies fast. It runs no EC2 or RDS. |
| **Endpoint** | The network address of a service in a Region: `s3.eu-west-3.amazonaws.com`. The Region is part of the name. |
| **Multi-AZ** | A setup with copies in two or more AZs (for example an RDS database with a standby copy in another AZ). |
| **Replica** | One of several identical copies of a program. In this lab: the three `api` containers. |
| **EC2, EBS, RDS** | **EC2**: virtual machines. **EBS**: the virtual disks attached to them. **RDS**: managed relational databases (Postgres, MySQL...). |
| **ALB** (Application Load Balancer) | Spreads incoming web requests over several servers and stops sending to a broken one. |
| **Auto Scaling** | Starts or stops copies of a server automatically, to follow the load or to replace a failed one. |
| **CDN / DNS** | **CDN**: a network that keeps copies of files close to users (CloudFront). **DNS**: the system that turns names into addresses (Route 53). |

## The idea
**Everyday analogy.** A bank with branches. A **Region** is a *city*; an **Availability Zone** is a *branch in a different district* of that city, with its own building, electricity and generator. If one branch loses power, the others carry on, and customers walk a few minutes to another. Two cities (two Regions) are separate banks of the same company: an earthquake in one does not touch the other, but moving money between them takes longer and is something you have to arrange. A **kiosk in a shopping mall** that only prints statements is an **edge location**: close to everyone, but not a place where accounts are kept.

**Precisely.** AWS organises its infrastructure in three levels:
- **Region**: independent, with its own prices, its own list of available services, and its **own copy of everything you create there**. Nothing is copied to another Region unless you ask (replicate a bucket, copy a snapshot, set up a cross-Region database replica). That isolation is also a promise: your data stays in the Region you chose.
- **Availability Zone**: inside a Region, **connected by fast private links**. You pick the AZ for resources that live in one place: an EC2 instance, a subnet, an EBS disk. Services that are **managed** across AZs (an ALB, S3, DynamoDB) hide this from you.
- **Edge locations**: hundreds of small sites, only for delivering content and answering DNS.

```mermaid
flowchart TB
  subgraph R["Region eu-west-3 (Paris), independent of every other Region"]
    subgraph A["AZ eu-west-3a"]
      a1["EC2: api replica 1"]
      d1[("RDS primary")]
    end
    subgraph B["AZ eu-west-3b"]
      a2["EC2: api replica 2"]
      d2[("RDS standby (Multi-AZ)")]
    end
    subgraph C["AZ eu-west-3c"]
      a3["EC2: api replica 3"]
    end
    alb["ALB (spans the AZs)"] --> a1 & a2 & a3
    a1 & a2 & a3 --> d1
    d1 -. "synchronous copy" .-> d2
  end
  user((Users)) --> alb
```

**Where each thing lives.** This table drives most design decisions:

| Scope | Examples | What it means for you |
|---|---|---|
| **Global** | IAM, Route 53, CloudFront (the control plane) | One configuration for the whole account; not tied to a Region. |
| **Regional** | S3 buckets, ALB, SQS, DynamoDB, Lambda, an ECS cluster, a VPC | You create it **in a Region**; it is spread over AZs by AWS (or by you across subnets). A bucket name is unique worldwide, but its data stays in its Region. |
| **Zonal** (one AZ) | An EC2 instance, an EBS volume, a **subnet** | If that AZ fails, the resource is unavailable. You get HA by creating **copies in other AZs** and putting a load balancer in front. |

**Choosing a Region.** Four questions, in this order of importance: (1) **Rules**: must the data stay in a given country or area? (2) **Latency**: pick the Region closest to most users (a test from the browser shows it). (3) **Services**: new services reach some Regions first. (4) **Price**: the same resource costs different amounts in different Regions. For a European or North-African audience the usual choices are the Regions in Europe (Paris, Ireland, Frankfurt, Spain...).

**What "highly available" costs.** Two AZs protect you from a data-center failure, but you pay for the copies and for **data transfer between AZs**; a whole-Region failure still stops you unless you also run in a second Region (more cost and complexity, justified only when the business demands it).

## The code, line by line
A Region appears in your code and configuration in two places. The lab's, trimmed:

```python
# api/main.py (and worker/worker.py)
boto3.client(
    "s3",
    endpoint_url=endpoint_url,        # where the service is: the lab's S3, not an amazonaws.com address
    region_name="us-east-1",          # the Region the request is signed for
    ...
)
```
```yaml
# docker-compose.yml, the job that creates the bucket
AWS_DEFAULT_REGION: us-east-1
aws --endpoint-url http://s3:8333 s3 mb "s3://$$S3_BUCKET"
```

| Line | What it does | If you change or remove it |
|---|---|---|
| `endpoint_url=...` | Tells the SDK to call this address. Without it the SDK builds the real one from the Region: `https://s3.us-east-1.amazonaws.com`. | Remove it and the lab's code would try to reach real AWS (and fail without real credentials): this one argument is the whole difference between the lab and production. |
| `region_name="us-east-1"` | The Region put into the **signature** ([AWS 02](./02-iam.md): the credential scope `date/region/service`) and used to pick the real endpoint. | Real AWS refuses a request signed for another Region than the bucket's. The lab's S3 does **not** check (see below). |
| `AWS_DEFAULT_REGION` | The Region the AWS CLI uses when none is given on the command line. | Without it the CLI asks for a region and stops. |
| `--endpoint-url http://s3:8333` | The same idea for the command-line tool. | |

## The commands
| Command / flag | Meaning |
|---|---|
| `docker info --format '...{{.OperatingSystem}}, {{.NCPU}} CPUs, {{.Name}}'` | Facts about the Docker engine: one engine means one machine (here Docker Desktop's virtual machine). `--format` selects fields with a Go template. |
| `docker compose ps --format '{{.Name}}' \| wc -l` | List the containers of the lab and count the lines (`wc -l`). In your terminal type a plain `|`; the backslash is only how a `|` is written inside a table cell. |
| `docker stop NAME` / `docker start NAME` | Stop or start one container, to play "an instance fails". |
| `docker compose stop api` / `docker compose up -d --wait api` | Stop **all** replicas of the service at once, then start them and wait until they are healthy. |
| `curl -s -o /dev/null -w '%{http_code} ' URL` | Send a request, discard the body, print only the status code (`-w`), followed by a space, so several answers stay on one line. |

## Hands-on
Nothing here touches AWS. The lab runs on **one Docker engine, on one machine**: it is a single failure domain, like a single AZ. Two experiments show what that means (the load balancer is at `http://127.0.0.1:8088`).

```bash
docker info --format '  one Docker engine: {{.OperatingSystem}}, {{.NCPU}} CPUs, {{.Name}}'
docker compose ps --format '{{.Name}}' | wc -l | sed 's/^ */  containers in the lab: /'
# an instance fails: one replica stopped, six requests
docker stop aws-local-lab-api-2 >/dev/null; sleep 2
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code} ' http://127.0.0.1:8088/health; done; echo
docker start aws-local-lab-api-2 >/dev/null
# the whole failure domain fails: all replicas stopped together, six requests
docker compose stop api >/dev/null 2>&1; sleep 2
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code} ' http://127.0.0.1:8088/health; done; echo
docker compose up -d --wait api 2>&1 | tail -1; sleep 6
curl -s -o /dev/null -w 'after starting them again: HTTP %{http_code}\n' http://127.0.0.1:8088/health
```
```text
  one Docker engine: Docker Desktop, 16 CPUs, docker-desktop
  containers in the lab: 12
200 200 200 200 200 200 
502 502 502 502 502 502 
 Container aws-local-lab-api-2 Healthy 
after starting them again: HTTP 200
```
(The `sed` only adds a label in front of the count, 12 at that moment; `Container ... Healthy` is the last line of `docker compose up -d --wait`. The number changes as the lab grows: each new step may add a container.) **How to read it:**
- **One engine, 12 containers.** All of them share one machine: the same power, the same disk, the same network card. That is **one failure domain**, however many containers it holds.
- **Losing one replica is harmless**: six requests, six `200`. The load balancer sent everything to the two replicas left. This is **instance-level** redundancy, which is what the three replicas of [Lab 02](../../labs/02-load-balancing.md) give.
- **Losing every replica at once** gives six `502 Bad Gateway`: the load balancer is alive, but nothing is behind it. This stands for **the failure of the zone** they all live in. Three replicas are not "high availability" if they share a failure domain: that is why real deployments place replicas **in different AZs**.
- After the restart, `200` again: recovery works, but it required someone (or something, such as Auto Scaling) to start the instances.

**What the lab cannot show.** The Region in the code is a plain string. The lab's S3 accepted a request signed for **`eu-west-1`** exactly like one signed for `us-east-1` (see [AWS 02](./02-iam.md), part A), where real S3 would refuse it. There is no distance, so no latency difference between "Regions", no data residency, no cross-AZ traffic charge, and no second AZ to fail over to. A design on paper (below) is the only honest way to practise this.

## What if…?
**…the three replicas were spread over three AZs, with a database standby in one of them?** Using the diagram above, here is what each failure does (a design reasoning, not an experiment):

| Failure | What happens |
|---|---|
| One EC2 instance dies | The ALB stops sending traffic to it (health check); the two others serve; Auto Scaling starts a replacement. |
| AZ `eu-west-3a` is lost (replica 1 **and** the RDS primary) | The ALB uses replicas 2 and 3 in the other AZs. RDS **fails over**: the standby in `3b` becomes the primary after about a minute or two, during which writes fail. Users see errors briefly, then normal service. |
| The whole Region is lost | Everything is down. Only a second Region (replicated data, DNS failover) would help: rarely worth its cost. |

## In short
1. A **Region** is an independent geographic area; an **AZ** is a separate data center (or group) inside it; **edge locations** only deliver content. Data stays in its Region unless you copy it.
2. Some resources are **zonal** (an instance, a subnet, a disk), others **regional** (S3, ALB, SQS), a few **global** (IAM, Route 53). **High availability** means copies in several AZs behind a load balancer.
3. The lab runs in **one** failure domain: losing one replica is harmless (`200`), losing all of them stops everything (`502`). Regions and AZs cannot be simulated locally; they are designed on paper.

## Check your understanding
1. What is the difference between a Region and an Availability Zone?
2. Is an EC2 instance regional or zonal? And an S3 bucket? What does that change for availability?
3. Why are three replicas on one machine not highly available? What did the experiment show?
4. Give two reasons to pick one Region instead of another.
5. In the lab, why was a request signed for `eu-west-1` accepted by the local S3, and what would real S3 have done?

<details><summary>Answers</summary>

1. A Region is a geographic area with its own independent set of services and data; an AZ is one data center (or a small group of them) inside a Region, with separate power, cooling and network, connected to the other AZs of the Region by fast links.
2. An EC2 instance is **zonal**: it lives in one AZ and is lost if that AZ fails, so you run copies in several AZs. An S3 bucket is **regional**: AWS stores its data across several AZs of the Region by itself.
3. They share one failure domain (one machine). Stopping one replica changed nothing (six `200`), but stopping all three together gave six `502`: redundancy inside one failure domain protects against instance failure, not against the failure of the domain.
4. Any two of: legal rules about where data may live; latency to the users; availability of a service in that Region; price.
5. The lab's S3 (SeaweedFS) does not check the Region in the signature, because it has no concept of Regions. Real S3 would refuse the request, because the signature scope (`date/region/service`) must match the Region where the bucket is.

</details>

## Official documentation
- [AWS Global Infrastructure: Regions and Availability Zones](https://aws.amazon.com/about-aws/global-infrastructure/regions_az/) (the current map and the list of Regions)
- [Regions, Availability Zones and Local Zones (EC2 user guide)](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-regions-availability-zones.html)
- [Regional and zonal services: resilience in the AWS Well-Architected Reliability pillar](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/welcome.html)
- [AWS service endpoints](https://docs.aws.amazon.com/general/latest/gr/rande.html)

## Where you use this in the project
- [Lab 00](../../labs/00-setup.md): the theory of what AWS is and what a laptop cannot simulate; every lab ends with a "Going to real AWS" section that names the Regions-and-AZs consequences (multi-AZ database, ALB across AZs, subnets per AZ).
- [Lab 02](../../labs/02-load-balancing.md): three replicas behind a load balancer, the local version of instances in several AZs; [Lab 03](../../labs/03-networking.md) and [AWS 04 - VPC](./04-vpc.md): a **subnet** lives in **one** AZ.
- [AWS 06 - RDS](./06-rds.md) and [AWS 02 - IAM](./02-iam.md): the Multi-AZ standby, and the Region in the request signature.
