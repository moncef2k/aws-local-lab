# AWS 10 — SQS: standard and FIFO queues

> **Course:** [AWS](./README.md)  ·  **Time:** ~45 min  ·  **Needs:** [Redis basics (Caching 02)](../caching/02-redis-data-types.md) for the lists used in the lab
> **Used in the labs:** [Lab 07, steps 22–25](../../labs/07-queues-workers.md) (the Redis queue and the worker); SQS itself comes back in Phase 3 (the local emulator)

*This module never touches a real AWS account. The lab's queue is a Redis list; the experiments below imitate SQS's rules with a **toy** built on a throw-away Redis (the script is in [`examples/sqs_semantics.py`](./examples/sqs_semantics.py)). It shows the behaviour, not the real service.*

## What you will learn
- Say what a **message queue** is for, and what SQS adds to a simple list: **visibility timeout**, **retries**, **dead-letter queues**, durability.
- Explain **at-least-once delivery** and why consumers must be **idempotent**.
- Tell **standard** queues from **FIFO** queues and choose between them.
- Map the lab's Redis queue and worker to SQS, and say what the lab does *not* have.

## Words you need
| Word | Plain-words meaning |
|---|---|
| **Queue** | A line of messages waiting to be handled, first in first out (roughly). |
| **Message** | One unit of work or information: a short text (SQS: up to 1 MiB) such as a job id and its parameters. |
| **Producer / consumer** | The program that **sends** messages (the API) and the program that **receives and handles** them (the worker). |
| **Decoupling** | Producer and consumer do not wait for each other: the producer returns at once, the consumer works at its own pace, either can be restarted or scaled alone. |
| **Receive** | Asking the queue for a message. In SQS the message is **not removed**: it is hidden for a while. |
| **Delete (acknowledge)** | Telling the queue "I handled it, remove it". Only now is it gone for good. |
| **Visibility timeout** | How long a received message stays **hidden** from other consumers (SQS default 30 s, up to 12 h). If it is not deleted by then, it becomes visible again: the consumer probably crashed. |
| **At-least-once delivery** | A message is delivered **one or more times**: never lost, but possibly twice (after a timeout, or because a delete failed). |
| **Idempotent** | An operation that gives the same result if done twice. Needed because of at-least-once: making the same thumbnail twice must be harmless ([Lab 07](../../labs/07-queues-workers.md)). |
| **Receive count** | How many times a message has been received. It grows each time a message reappears after a timeout. |
| **Dead-letter queue (DLQ)** | A second queue where a message goes after too many failed receives (`maxReceiveCount`), so one **poison** message does not loop for ever and can be inspected. |
| **Long polling** | A receive that **waits** up to 20 s for a message instead of answering "nothing" at once: fewer empty calls, lower cost. |
| **FIFO** | *First in, first out*: a queue type that keeps the **order** of messages and removes **duplicates**. |
| **Message group** | In FIFO, messages with the same group id are delivered strictly in order; different groups can be handled in parallel. |
| **Deduplication id** | In FIFO, a label of a message: a message with the same id sent within 5 minutes is accepted but not queued again. |
| **SNS** | The AWS publish/subscribe service: one message is **fanned out** to many subscribers, often several SQS queues. |

## The idea
**Everyday analogy.** A restaurant kitchen's **order rail**. The waiter (producer) clips the ticket and leaves at once; the cook (consumer) takes the next ticket **when free**. In SQS the cook does not tear the ticket off the rail: he **turns it face-down** (receive: hidden for the visibility timeout) and cooks. When the dish is done he **throws the ticket away** (delete). If he faints with the ticket face-down, after a while it **turns face-up again** (visibility timeout ends) and another cook takes it: the order is never lost, but could be cooked **twice** if the first cook had in fact finished but not yet thrown it away (at-least-once). A ticket that every cook fails on, again and again, is eventually **taken off the rail** into a **"problems" box** (the dead-letter queue) for the manager. A **FIFO** rail has numbered tickets, strict order within each table (message group), and ignores a ticket written twice by mistake (deduplication).

**Precisely.** SQS (*Simple Queue Service*) is a **fully managed, durable queue**: messages are stored redundantly across Availability Zones ([AWS 01](./01-regions-and-azs.md)), the service scales by itself and you pay per request. The consumer's loop is always the same: **receive, process, delete**.

```mermaid
sequenceDiagram
  participant P as Producer (the API)
  participant Q as SQS queue
  participant C as Consumer (the worker)
  P->>Q: SendMessage(job 42)
  P-->>P: answers the user at once (202 Accepted)
  C->>Q: ReceiveMessage (long polling, waits up to 20 s)
  Q-->>C: job 42 (now hidden for the visibility timeout)
  C->>C: process (resize the image)
  C->>Q: DeleteMessage(job 42)
  Note over C,Q: if the consumer crashes before the delete, job 42 becomes visible again after the timeout and is received a second time
```

| | **Standard queue** | **FIFO queue** |
|---|---|---|
| Delivery | **At least once** (rarely twice) | **Exactly-once processing** inside the dedup window, if consumers behave |
| Order | **Best effort**: usually in order, not guaranteed | **Strict**, within a message group |
| Throughput | Nearly unlimited | Limited (hundreds of messages per second per queue by default, more in high-throughput mode and with batching) |
| Name | any | must end in `.fifo` |
| Use when | Order does not matter or the consumer can reorder; most jobs (thumbnails, e-mails) | Order matters (bank operations on one account, updates to one record) or duplicates are costly |

*Other numbers to know (as documented at the time of writing; check the pages linked below): a message is kept 4 days by default and up to 14 days; a message can be delayed up to 15 minutes; a batch has up to 10 messages.*

**SQS with other services.** A **Lambda** function can be attached to a queue (AWS polls the queue for you and calls the function with batches). An **S3 event** can post a message when an object is created (the usual start of a thumbnail pipeline). **SNS + SQS** gives fan-out. An **Auto Scaling** policy can add workers when the queue grows (the metric `ApproximateNumberOfMessagesVisible` in CloudWatch).

**The lab's queue.** The API pushes the job id on a Redis list; the worker moves it to a second list while it works and removes it when done. That is the **same receive-process-delete idea**, built by hand:

| SQS | The lab (Redis) |
|---|---|
| `SendMessage` | `LPUSH queue:jobs <id>` in the API (inside a transaction that also writes the job's record) |
| `ReceiveMessage` (long polling) | `BLMOVE queue:jobs queue:processing RIGHT LEFT <timeout>`: takes the oldest id, **moves** it to the processing list, and waits up to the timeout if the queue is empty |
| the message is **hidden** while handled | the id sits in `queue:processing` |
| `DeleteMessage` | `LREM queue:processing 1 <id>` |
| visibility timeout expires, message reappears | **only when a worker starts**: `requeue_unfinished` moves everything left in `queue:processing` back to `queue:jobs` |
| dead-letter queue, `maxReceiveCount` | **none**: a failing job is marked `failed` with its error and removed; it is never retried |
| durability across zones | **none**: a cache-style Redis with no disk (a restart loses the queue, the open point noted in [Lab 07](../../labs/07-queues-workers.md)) |

## The code, line by line
The consumer's core in the lab (`worker/worker.py`, trimmed):

```python
job_id = r.blmove(QUEUE_KEY, PROCESSING_KEY, POLL_SECONDS, "RIGHT", "LEFT")   # receive (and hide)
...                                                                           # process the job
r.lrem(PROCESSING_KEY, 1, job_id)                                             # delete (acknowledge)

def requeue_unfinished(r):                                                    # at start-up: the "timeout"
    while r.lmove(PROCESSING_KEY, QUEUE_KEY, "LEFT", "RIGHT") is not None:
        ...
```

| Line | What it does | If you change or remove it |
|---|---|---|
| `r.blmove(QUEUE_KEY, PROCESSING_KEY, POLL_SECONDS, "RIGHT", "LEFT")` | Atomically takes the **oldest** id (the right end of `queue:jobs`) and puts it at the left end of `queue:processing`; **blocks** up to `POLL_SECONDS` if the queue is empty (like long polling). The move is one step, so a crash cannot lose the id between the two lists. | Using `RPOP` (take and forget) would lose the job if the worker died right after: there would be no "hidden but not deleted" state. |
| `r.lrem(PROCESSING_KEY, 1, job_id)` | Removes the id from the processing list: the acknowledgement. | Without it the id stays in `queue:processing` and the next worker start would **run the job again**. |
| `requeue_unfinished` | On start, puts every id left in the processing list back at the front of the line. This is the lab's (crude) answer to "the consumer died": **recovery at restart**, where SQS recovers **by the clock**. | Without it a crashed job would be stuck in `queue:processing` for ever. |

The **toy** [`examples/sqs_semantics.py`](./examples/sqs_semantics.py) (about 65 lines) implements the other half, on a Redis sorted set whose score is "the moment the message becomes visible": `receive` raises that score by the visibility timeout (hiding it) and counts the receives, a message received more than `MAX_RECEIVES` times goes to a dead-letter list, and `send_dedup` uses `SET key 1 NX EX 300` (set only if absent, expires after 300 s) as FIFO's deduplication.

## The commands
| Command / call | Meaning |
|---|---|
| `docker network create sqs-net` | A private network just for the experiment, so the script can reach the Redis container by name. Removed at the end (`docker network rm sqs-net`). |
| `docker run -d --rm --name sqs-redis --network sqs-net redis:8.10.3-alpine3.23 redis-server --save "" --appendonly no` | A throw-away Redis (the lab's version): `-d` background, `--rm` delete when stopped, `--name` so the script finds it as `sqs-redis`, no disk persistence. |
| `docker run --rm --network sqs-net -v "$D:/demo:ro" -w /demo --user 10001 aws-local-lab-api:0.1.0 python sqs_semantics.py` | Run the script in the project's API image (it has the `redis` Python library): `-v` shows the folder read-only as `/demo`, `-w` starts there, `--user 10001` runs as an ordinary user. |
| `ZADD` / `ZRANGEBYSCORE` / `ZREM` (inside the script) | Redis sorted-set commands: add a member with a score, read the members whose score is in a range, remove one. Here the score is a time. |
| `HINCRBY q:receives body 1` | Add 1 to a field of a hash: the receive count of a message. |
| `SET key 1 NX EX 300` | Set only if the key does not exist (`NX`), and delete it after 300 s (`EX`). |

## Hands-on
With the script saved as `docs/courses/aws/examples/sqs_semantics.py`:

```bash
export MSYS_NO_PATHCONV=1                    # Git Bash on Windows
docker network create sqs-net
docker run -d --rm --name sqs-redis --network sqs-net redis:8.10.3-alpine3.23 redis-server --save "" --appendonly no
D="$(pwd -W)/docs/courses/aws/examples"      # on Linux or macOS: D="$(pwd)/docs/courses/aws/examples"
docker run --rm --network sqs-net -v "$D:/demo:ro" -w /demo --user 10001 aws-local-lab-api:0.1.0 python sqs_semantics.py
docker stop sqs-redis; docker network rm sqs-net
```
```text
1) a message is received, processed and deleted: it is gone
   receive -> ('job-1', 1) | then delete | receive -> None
2) a consumer takes a message and crashes (never deletes): it comes back after the visibility timeout
   t=0 s   receive -> ('job-2', 1)
   t=0 s   receive again right away -> None (hidden: the first consumer may still be working)
   t=2 s   receive -> ('job-2', 2) (visible again: delivered a second time = at-least-once)
3) a message that keeps failing is moved to the dead-letter queue after 3 receives
   third receive  -> ('job-2', 3)
   next attempt   -> DEAD
   dead-letter queue now holds: ['job-2'] | main queue holds: 0
4) FIFO-style deduplication: the same dedup id sent twice
   first  send_dedup -> enqueued
   second send_dedup -> duplicate, ignored
   messages in the queue: 1
```
**How to read it:**
1. **The normal path.** `receive` returns the message with its **receive count** (1); after `delete` the next `receive` finds nothing. Receive, process, **delete**.
2. **The crash.** The consumer received `job-2` and never deleted it. Right away a second `receive` gets **nothing**: the message is **hidden** (the first consumer might still be working). After the visibility timeout (2 s here, 30 s by default in SQS) it is **visible again** and delivered **a second time**, its receive count now **2**. That is **at-least-once**: it was not lost, and the second delivery is why consumers must be idempotent.
3. **The poison message.** It was received a third time (count 3) and failed again; at the next attempt the count would exceed the limit, so the message is moved to the **dead-letter queue** (`DEAD`) and the main queue is empty. In real SQS you attach a DLQ to the queue with `maxReceiveCount` and set an alarm on its size.
4. **Deduplication.** The second send with the same deduplication id was accepted but **not queued**: one message in the queue.

**In the lab itself**, the two lists read in the lab's Redis (the password comes from the container's environment):
```bash
for k in queue:jobs queue:processing; do
  printf '%s -> ' "$k"; docker compose exec -T redis sh -c "REDISCLI_AUTH=\"\$REDIS_PASSWORD\" redis-cli llen $k" | tr -d '\r'
done
```
```text
queue:jobs -> 0
queue:processing -> 0
```
(`LLEN` is the length of a list; `printf` writes the label before each answer, and `tr -d '\r'` removes the carriage return.) Both are empty when the worker is idle: nothing waits, nothing is half-handled. An id that stays in `queue:processing` for long means a stuck or dead worker.

## What if…?
**…handling a message takes longer than the visibility timeout?** Step 2 of the experiment shows the rule that matters: after the timeout the message becomes visible **whatever the first consumer is doing**. If a job needs 60 s and the timeout is 30 s, a second consumer receives the same message while the first is still working: **two workers, one job**. On SQS the cure is a visibility timeout longer than the longest job, or extending it from the consumer while it works. The lab avoids the question in a crude way: its recovery runs only when a worker **starts**, never by a clock, at the price of leaving a crashed job stuck in `queue:processing` until then. (This follows from step 2; it is not a separate experiment.)

## In short
1. A queue **decouples** producer and consumer. SQS is a managed, durable queue: **receive** (message hidden for the visibility timeout), **process**, **delete**.
2. Delivery is **at least once**: a message not deleted in time comes back, so consumers must be **idempotent**; after `maxReceiveCount` failures it goes to a **dead-letter queue**. **FIFO** queues add strict order per message group and deduplication, at a lower throughput.
3. The lab's Redis queue has the same loop (`BLMOVE` = receive, `LREM` = delete) but **no timeout clock, no dead-letter queue and no durability**: recovery only at worker start.

## Check your understanding
1. Why does SQS not remove a message when it is received? What does it do instead?
2. What can cause a message to be delivered twice with a standard queue, and what must the consumer therefore be?
3. What is a dead-letter queue for, and what triggers a message's move to it?
4. When would you choose a FIFO queue instead of a standard queue, and what do you give up?
5. In the lab, which Redis command plays the role of `DeleteMessage`, and what happens if the worker forgets to call it?

<details><summary>Answers</summary>

1. Because the consumer might crash before finishing: if the message were removed at once, the work would be lost. SQS **hides** it for the visibility timeout; only `DeleteMessage` removes it for good, and if no delete comes the message becomes visible again.
2. A consumer received it and did not delete it in time (it crashed, was slow, or the delete call failed), so it reappears and is received again. The consumer must be **idempotent**: handling the same message twice must have the same result as handling it once.
3. A DLQ keeps messages that could not be handled, so one **poison** message does not loop for ever and can be inspected later. A message is moved when its receive count exceeds the queue's `maxReceiveCount`.
4. When the **order** of messages matters or **duplicates** are costly (updates to one record, operations on an account). You give up throughput (limited) and some simplicity (message groups, deduplication ids, a `.fifo` name).
5. `LREM queue:processing 1 <id>`. If the worker forgets it, the id stays in the processing list and is put back in the queue and **run again** the next time a worker starts.

</details>

## Official documentation
- [What is Amazon SQS?](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/welcome.html) and [standard vs FIFO queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-queue-types.html)
- [Visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html) and [dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)
- [Short and long polling](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-short-and-long-polling.html) and [FIFO queue concepts](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/FIFO-queues-understanding-logic.html)
- [Redis `BLMOVE`](https://redis.io/docs/latest/commands/blmove/) (the lab's receive)

## Where you use this in the project
- [Lab 07, steps 22–25](../../labs/07-queues-workers.md): the Redis queue, the worker with `BLMOVE`, the acknowledgement with `LREM`, the recovery of orphaned jobs and the graceful stop.
- [Caching 02](../caching/02-redis-data-types.md): the list commands used; [Caching 03](../caching/03-eviction-and-maxmemory.md): why a cache-style Redis can lose the queue.
- [AWS 08 - S3](./08-s3.md): the usual producer (an S3 event creates the message); Phase 3 of the plan replaces the Redis queue by SQS on a local emulator.
