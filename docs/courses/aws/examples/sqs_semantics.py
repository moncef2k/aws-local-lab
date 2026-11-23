"""A toy SQS built on a real Redis, to see the rules of a message queue: visibility timeout,
at-least-once delivery, receive count and a dead-letter queue, plus FIFO-style deduplication.
It is NOT the lab's queue (that one is a Redis list, Lab 07); it only imitates how SQS behaves.

Run it against a throw-away Redis reachable under the name "sqs-redis" (see the module)."""
import time

import redis

r = redis.Redis(host="sqs-redis", decode_responses=True)
r.flushall()

VISIBILITY = 2          # seconds a received message stays hidden (SQS default: 30)
MAX_RECEIVES = 3        # after this many receives without a delete, the message goes to the dead-letter queue


def send(body):
    r.zadd("q:messages", {body: time.time()})            # score = the moment it becomes visible (now)


def receive():
    """Return one visible message and hide it for VISIBILITY seconds (or None)."""
    now = time.time()
    for body in r.zrangebyscore("q:messages", 0, now, start=0, num=1):
        count = r.hincrby("q:receives", body, 1)
        if count > MAX_RECEIVES:                          # too many failed attempts: move it, do not deliver
            r.zrem("q:messages", body)
            r.rpush("q:dead-letter", body)
            return "DEAD"
        r.zadd("q:messages", {body: now + VISIBILITY})    # hidden until now + VISIBILITY
        return body, count
    return None


def delete(body):
    r.zrem("q:messages", body)
    r.hdel("q:receives", body)


def send_dedup(body, dedup_id):
    """FIFO-style: the same dedup id inside the window is accepted but not enqueued twice."""
    if r.set(f"q:dedup:{dedup_id}", 1, nx=True, ex=300):
        send(body)
        return "enqueued"
    return "duplicate, ignored"


print("1) a message is received, processed and deleted: it is gone")
send("job-1")
print("   receive ->", receive(), "| then delete | receive ->", (delete("job-1"), receive())[1])

print("2) a consumer takes a message and crashes (never deletes): it comes back after the visibility timeout")
send("job-2")
print("   t=0 s   receive ->", receive())
print("   t=0 s   receive again right away ->", receive(), "(hidden: the first consumer may still be working)")
time.sleep(VISIBILITY + 0.3)
print(f"   t={VISIBILITY} s   receive ->", receive(), "(visible again: delivered a second time = at-least-once)")

print(f"3) a message that keeps failing is moved to the dead-letter queue after {MAX_RECEIVES} receives")
time.sleep(VISIBILITY + 0.3)
print("   third receive  ->", receive())
time.sleep(VISIBILITY + 0.3)
print("   next attempt   ->", receive())
print("   dead-letter queue now holds:", r.lrange("q:dead-letter", 0, -1), "| main queue holds:", r.zcard("q:messages"))

print("4) FIFO-style deduplication: the same dedup id sent twice")
print("   first  send_dedup ->", send_dedup("order-7", "order-7-v1"))
print("   second send_dedup ->", send_dedup("order-7", "order-7-v1"))
print("   messages in the queue:", r.zcard("q:messages"))
