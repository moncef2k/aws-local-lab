# AWS 02 — IAM: users, roles, policies, access keys

> **Course:** [AWS](./README.md)  ·  **Time:** ~50 min  ·  **Needs:** nothing ([AWS 07](./07-elasticache.md) and [Lab 06](../../labs/06-object-storage.md) show the credentials in use)
> **Used in the labs:** [Lab 06, steps 18–21](../../labs/06-object-storage.md) (the fake access key and secret of the local S3, and presigned URLs)

*This module never touches a real AWS account. Everything run below is done on the lab's local S3 (SeaweedFS), and the policy evaluator is a toy written for the exercise.*

## What you will learn
- Say what **IAM** is and separate **authentication** (who are you?) from **authorization** (what may you do?).
- Name the pieces: **root user**, **users**, **groups**, **roles**, **policies**, **access keys**, **temporary credentials**.
- Read an IAM **policy** (`Effect`, `Action`, `Resource`) and predict its decision, including the rule "an explicit Deny always wins".
- Explain why code running on AWS should use a **role**, not an access key written in a file.
- See, on the lab's S3, what a wrong key, a wrong secret, a changed signature and an expired presigned URL look like.

## Words you need
| Word | Plain-words meaning |
|---|---|
| **IAM** (Identity and Access Management) | The AWS service that decides **who** can do **what** on **which** resources. It is free, global, and is in front of every other service. |
| **Authentication** | Proving who you are (a password, an access key, a signature). |
| **Authorization** | Deciding, once you are known, whether you may do the thing you asked. |
| **Principal** | Whoever sends a request: a person (user), a program, an AWS service, a role being used. |
| **Root user** | The account owner, created with the account's e-mail address. It can do **everything** and cannot be restricted: it is locked away with MFA and not used day to day. |
| **IAM user** | A named identity inside an account, for one person or one program, with its own permissions. |
| **Group** | A set of users that share permissions ("developers"). |
| **Role** | An identity **without a password or permanent key** that a trusted principal can **assume** for a while (an EC2 instance, an ECS task, a Lambda function, a person from another account). Each assumption gives **temporary credentials**. |
| **Policy** | A JSON document of permissions. Attached to a user, group or role (an *identity* policy), or to a resource such as a bucket (a *resource* policy). |
| **Statement** | One rule inside a policy: `Effect` (`Allow` or `Deny`), `Action` (`s3:GetObject`), `Resource` (an ARN), optionally a `Condition`. |
| **ARN** (Amazon Resource Name) | The unique name of any AWS object: `arn:aws:s3:::uploads/originals/cat.png` (partition, service, region, account, resource; S3 leaves region and account empty). |
| **Access key** | A pair for programs: an **access key id** (public part, like a user name, starts with `AKIA` for long-term keys) and a **secret access key** (like a password, shown once at creation, never sent over the network). |
| **STS** (Security Token Service) | The service that hands out **temporary** credentials when a role is assumed: an access key id (starting with `ASIA`), a secret and a **session token**, valid from 15 minutes to 12 hours. |
| **Least privilege** | Give each identity the **smallest** set of permissions it needs, and nothing more. |
| **Signature (SigV4)** | The way every AWS request proves its sender: the request is signed with a key **derived from the secret**, the date, the region and the service. The secret itself is never sent. |
| **Presigned URL** | A link that carries a signature in its query string, so that anyone holding it can make **one specific request** until it expires, using the permissions of the identity that signed it. |
| **SDK** | A library (here `boto3` for Python) that finds credentials, signs requests and calls the service for you. |
| **EC2, ECS, Lambda** | Three ways to run your program on AWS: a virtual machine (**EC2**), a container service (**ECS**), a function started on demand (**Lambda**). Each can be given a role. |
| **MFA** (multi-factor authentication) | A second proof besides the password, such as a code from a phone app. The root user should always have it. |

## The idea
**Everyday analogy.** An office building. At the entrance a guard checks your **badge** (authentication: *who are you?*). Then every door checks the **list of rooms your badge opens** (authorization: *may you enter here?*). The owner has a master key that opens everything and sits in a safe (the **root user**). Staff have personal badges (**users**). Visitors and contractors get a **day pass** that opens a few doors and stops working in the evening (a **role** assumed through STS: temporary credentials). A machine in the building, such as the delivery robot, does not get a badge written on a sticky note; it is given the day pass of "robot" when it starts (an **instance or task role**). The list of rooms is a **policy**, written once and attached to a badge or a group of badges.

**Precisely.** Every request to AWS (a click in the console, an SDK call, a `curl` with a presigned URL) goes through IAM, which asks two questions:

1. **Who is it?** The request carries a signature made with an access key (a user's, or the temporary one of a role). IAM recomputes it; if the key is unknown or the signature does not match, the answer is *access denied* before any permission is looked at.
2. **Is this action allowed on this resource?** IAM gathers every policy that applies and decides by one rule:

```mermaid
flowchart TD
  R["Request: principal + action + resource (simplified: one account, identity policies only)"] --> D{"any statement with Effect Deny that matches?"}
  D -- yes --> X["DENIED (an explicit Deny always wins)"]
  D -- no --> A{"any statement with Effect Allow that matches?"}
  A -- yes --> OK["ALLOWED"]
  A -- no --> I["DENIED (implicit: everything is denied unless allowed)"]
```

**Roles instead of keys.** A long-term access key is a secret that can leak (a commit, a log, a laptop). A **role** removes the secret from your code: when an ECS task or an EC2 instance starts with a role, the platform gives it temporary credentials through a local endpoint, the SDK finds them by itself, and they are renewed before they expire.

```mermaid
sequenceDiagram
  participant App as Your program (ECS task / EC2 / Lambda)
  participant SDK as boto3 (SDK)
  participant STS as STS
  participant S3 as S3
  App->>SDK: s3.get_object(...)
  SDK->>STS: the platform's identity: give me credentials for the task role
  STS-->>SDK: temporary key id (ASIA...), secret, session token, expiry
  SDK->>S3: GET /bucket/key, signed with the temporary key
  S3->>S3: IAM: signature valid? role allowed s3:GetObject on this ARN?
  S3-->>SDK: 200 + the object
  Note over SDK: before the expiry the SDK asks STS again
```

**How the SDK finds credentials** (the *credential chain*, first match wins): parameters in the code, environment variables (`AWS_ACCESS_KEY_ID`...), the shared files `~/.aws/credentials` and `~/.aws/config`, then the **container or instance role**. The same code runs on a laptop (keys) and in production (role) without change.

**In the lab.** There is **one** access key and one secret, in `.env` as `S3_ACCESS_KEY` and `S3_SECRET_KEY` (fake values). SeaweedFS accepts that single pair as its root credentials: whoever holds it can do **everything**, and there are no users, roles or policies. Every component (API, worker, the bucket-creation job) uses the same pair. That is enough to learn the *signing*, and it is exactly what one should **not** do in a real account.

## The code, line by line
**1. The identity policy for the lab's API, as a real account would have it** (the lab does not use it: it is the exercise). It allows exactly what the program does and denies deletion:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Sid": "ListTheBucket", "Effect": "Allow", "Action": "s3:ListBucket",
     "Resource": "arn:aws:s3:::uploads"},
    {"Sid": "WriteOriginals", "Effect": "Allow", "Action": "s3:PutObject",
     "Resource": "arn:aws:s3:::uploads/originals/*"},
    {"Sid": "ReadFiles", "Effect": "Allow", "Action": "s3:GetObject",
     "Resource": ["arn:aws:s3:::uploads/originals/*", "arn:aws:s3:::uploads/thumbnails/*"]},
    {"Sid": "NeverDeleteAnything", "Effect": "Deny", "Action": "s3:DeleteObject",
     "Resource": "arn:aws:s3:::uploads/*"}
  ]
}
```

| Line | What it does | If you change or remove it |
|---|---|---|
| `"Version": "2012-10-17"` | The version of the policy language. Always this value. | An old version disables some features (for example policy variables). |
| `"Sid"` | A free label for the statement, to read the policy and the audit logs. | Optional. |
| `"Effect": "Allow"` / `"Deny"` | What the statement does when it matches. | There is nothing between the two: no match means implicit deny. |
| `"Action": "s3:ListBucket"` | The API call, in `service:Operation` form. `*` is a wildcard (`s3:*`, `s3:Get*`). | `"s3:*"` allows every S3 operation: convenient and dangerous. |
| `"Resource": "arn:aws:s3:::uploads"` | The thing the action applies to. Note the **two shapes**: the *bucket* (`...:uploads`) for `ListBucket`, and *objects in it* (`...:uploads/originals/*`) for `PutObject` and `GetObject`. | Using the object ARN for `ListBucket` (a classic mistake) makes the permission never match. |
| `arn:aws:s3:::uploads/originals/*` | Every key under the prefix `originals/`. | Without `/*` it names only the bucket, not the files in it. |
| the `Deny` statement | Forbids deleting anything, whatever other statements allow. | Removed, deletion stays denied only by omission (implicit deny): fine until someone adds `s3:*` somewhere. The explicit Deny is a **guard rail**. |

**2. A toy evaluator** ([`examples/policy_eval.py`](./examples/policy_eval.py), about 50 lines: the policy above, six test requests and this decision order, the same as AWS; it only understands `Effect`, `Action` and `Resource` with `*`). The core:

```python
def matches(stmt, action, resource):             # does this statement apply to the request?
    return (any(fnmatch.fnmatch(action, a) for a in as_list(stmt["Action"]))
            and any(fnmatch.fnmatch(resource, r) for r in as_list(stmt["Resource"])))

def decide(action, resource):
    hits = [s for s in policy["Statement"] if matches(s, action, resource)]    # statements that apply
    if any(s["Effect"] == "Deny" for s in hits):         # 1. an explicit Deny wins
        return "DENY (explicit Deny: ...)"
    if any(s["Effect"] == "Allow" for s in hits):        # 2. otherwise an Allow is enough
        return "ALLOW (...)"
    return "DENY (implicit: nothing allows it)"          # 3. otherwise: denied
```

## The commands
| Command / flag | Meaning |
|---|---|
| `docker compose exec -T api python - < iam_demo.py` | Run a Python script **inside** the running `api` container (`-T` = no terminal), reading the program from the file given on the standard input (`python -` and `<`). The script reads the access key and secret from the container's own environment, so they are never typed or printed. |
| `boto3.client("s3", endpoint_url=..., aws_access_key_id=..., region_name=...)` | An S3 client. `endpoint_url` points it at the lab's S3 instead of AWS; the other two arguments are the credentials and the region it signs for. |
| `list_objects_v2(Bucket=..., MaxKeys=1)` | The S3 call "list the objects of a bucket" (at most 1 result): used here only to see whether the request is accepted. |
| `generate_presigned_url("get_object", Params=..., ExpiresIn=3)` | Build a signed link to download one object, valid for 3 seconds. Pure local calculation: no network call. |
| `urllib.request.urlopen(url)` | Call a URL from the standard library; an HTTP error such as 403 is raised as an exception, caught to print its code. |
| `docker run --rm -v "$D/docs/courses/aws/examples:/demo:ro" -w /demo python:3.12.16-slim-trixie python policy_eval.py` | The toy evaluator in a throw-away container (it needs only Python, no AWS): `--rm` deletes the container when it ends, `-v` shows the `examples` folder read-only as `/demo`, `-w` starts there. |
| `MSYS_NO_PATHCONV=1` (before `docker run`) | Git Bash on Windows only: stops it from rewriting `/demo` into a Windows path. |

## Hands-on
**A — the lab's S3 asks "who are you?"** The script [`examples/iam_demo.py`](./examples/iam_demo.py) (about 65 lines) lists the bucket with different identities, then tests a presigned URL. Run from the project folder with the lab up:

```bash
docker compose exec -T api python - < docs/courses/aws/examples/iam_demo.py
```
```text
1) authentication: who is asking? (list the bucket)
  right access key + right secret              -> allowed
  right access key + WRONG secret              -> SignatureDoesNotMatch (HTTP 403)
  unknown access key                           -> InvalidAccessKeyId (HTTP 403)
  no credentials at all (anonymous request)    -> HTTP 403
2) the region is part of the signature
  signed for region us-east-1 (the lab's)      -> allowed
  signed for region eu-west-1                  -> allowed
3) a presigned URL (a signed permission valid for 3 seconds)
  query parameters: ['X-Amz-Algorithm', 'X-Amz-Credential', 'X-Amz-Date', 'X-Amz-Expires', 'X-Amz-Signature', 'X-Amz-SignedHeaders']
  credential scope (date/region/service/type): 20261123/us-east-1/s3/aws4_request | expires in: 3 s
  the URL as issued                            -> HTTP 200
  one character of the signature changed       -> HTTP 403
  same signature, another object               -> HTTP 403
  the URL as issued, 4 seconds later           -> HTTP 403
```
(The three small helper functions of the script, `client`, `try_list` and `http_status`, only build a client, print the outcome and return an HTTP status. The script creates two tiny objects under `iam-demo/` for part 3 and deletes them at the end.) **How to read it:**
1. **Authentication has three distinct failures.** The right key with a **wrong secret** gives `SignatureDoesNotMatch` (the key exists, but the signature computed with the wrong secret does not match). An **unknown key id** gives `InvalidAccessKeyId`. **No credentials** at all is refused too (`403`). Only the right pair is accepted. Notice that the secret is never sent: the server recomputes the signature with its own copy.
2. **The region is part of the signature, but not checked here.** A request signed for `eu-west-1` was accepted by the lab's SeaweedFS. Real S3 would refuse it (the signature scope must match the region of the bucket; the usual error is `AuthorizationHeaderMalformed`). Another thing the lab **does not simulate**.
3. **A presigned URL is a signed permission.** Its query string holds the algorithm, the credential (key id plus the *scope* `20261123/us-east-1/s3/aws4_request`: date, region, service), the date, the lifetime (`X-Amz-Expires`, 3 s), the signed headers and the **signature**. The URL as issued works (`200`). **Changing one character** of the signature fails (`403`), and so does **reusing the signature for another object**: the signature covers the exact path. And **after the 3 seconds** it expires (`403`). (The `X-Amz-Credential` value contains the key id, which is why the demo prints only its scope.) The lab's API issues such links for downloads (Lab 06, step 20), for 300 seconds by default.

**B — a policy, evaluated.** The toy evaluator on the policy above and six requests:

```bash
D=$(pwd -W)    # Git Bash on Windows; on Linux or macOS: D=$(pwd)
MSYS_NO_PATHCONV=1 docker run --rm -v "$D/docs/courses/aws/examples:/demo:ro" -w /demo python:3.12.16-slim-trixie python policy_eval.py
```
```text
s3:PutObject     arn:aws:s3:::uploads/originals/cat.png         -> ALLOW (WriteOriginals)
s3:PutObject     arn:aws:s3:::uploads/thumbnails/cat-128.png    -> DENY (implicit: nothing allows it)
s3:GetObject     arn:aws:s3:::uploads/thumbnails/cat-128.png    -> ALLOW (ReadFiles)
s3:ListBucket    arn:aws:s3:::uploads                           -> ALLOW (ListTheBucket)
s3:DeleteObject  arn:aws:s3:::uploads/originals/cat.png         -> DENY (explicit Deny: NeverDeleteAnything)
s3:GetObject     arn:aws:s3:::other-bucket/secret.txt           -> DENY (implicit: nothing allows it)
```
**How to read it:** writing under `originals/` is allowed, but writing under `thumbnails/` is **not** (no statement allows it: implicit deny: that is the job of the worker's own, different policy). Reading thumbnails and listing the bucket are allowed. Deleting is refused by the **explicit Deny**, and reading another bucket is refused because nothing mentions it. In a real account the *worker* would get a second policy (read `originals/*`, write `thumbnails/*`) on its own role: each program, its own minimum.

## What if…?
**…the access key of the lab leaked?** Anyone holding `S3_ACCESS_KEY` and `S3_SECRET_KEY` could read, overwrite and delete **everything** in the store: there is no policy to limit them (that is the "one root pair" design above). In the lab the damage is a local, disposable bucket, which is why fake values in `.env` (never committed) are acceptable. On AWS the same mistake, with a key that has `s3:*` on `*`, is how real data is lost: a leaked long-term key can be used from anywhere until it is deactivated. This is reasoning from the demo above (everything is allowed with the one pair), not an experiment.

## In short
1. IAM answers two questions for every request: **authentication** (a valid signature made with a known key) and **authorization** (policies: an explicit `Deny` wins, else an `Allow` is needed, else it is denied).
2. Programs on AWS should use **roles** (temporary credentials from STS, renewed by the SDK), not access keys in files. Give each role the **least privilege**: one policy per program.
3. A **presigned URL** is a signed, expiring permission that borrows the rights of whoever signed it. The lab's single fake key pair stands in for all this, without users, roles or policies.

## Check your understanding
1. What is the difference between authentication and authorization? In the lab experiment, which kind of failure is `SignatureDoesNotMatch`?
2. A user has a policy that allows `s3:*` on every bucket and another that denies `s3:DeleteObject` on the bucket `uploads`. Can they delete an object of `uploads`? Why?
3. Why is a role better than an access key stored in a configuration file for a program running on ECS?
4. In the policy, why does `s3:ListBucket` use the resource `arn:aws:s3:::uploads` and `s3:GetObject` the resource `arn:aws:s3:::uploads/originals/*`?
5. A presigned URL has a lifetime of one hour but was signed with temporary role credentials that expire in ten minutes. How long does it work, and why?

<details><summary>Answers</summary>

1. Authentication: proving who you are. Authorization: deciding what you may do. `SignatureDoesNotMatch` is an **authentication** failure: the signature was made with a wrong secret, so the sender is not who it claims.
2. No. An explicit `Deny` that matches always wins over any `Allow`.
3. A role gives the task **temporary credentials** that the platform delivers and renews, so there is no long-term secret to leak or rotate in a file, and the permissions are those of the role (least privilege per program).
4. `ListBucket` is an operation on the **bucket** itself, so its resource is the bucket ARN. `GetObject` is an operation on **objects**, so its resource is an object ARN; the `/*` after a prefix covers every key under it.
5. About ten minutes at most. A presigned URL is only as valid as the credentials that signed it: when they expire, the URL stops working, even if its own expiry is later.

</details>

## Official documentation
- [IAM: what is IAM?](https://docs.aws.amazon.com/IAM/latest/UserGuide/introduction.html) and [policies and permissions](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies.html)
- [Policy evaluation logic](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic.html) (the order Deny, Allow, implicit deny)
- [IAM roles](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles.html) and [temporary credentials (STS)](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_temp.html)
- [Signing AWS requests with Signature Version 4](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_sigv.html) and [S3 presigned URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)
- [The credential provider chain of the SDK for Python (boto3)](https://boto3.amazonaws.com/v1/documentation/api/latest/guide/credentials.html)

## Where you use this in the project
- [Lab 06, steps 18–21](../../labs/06-object-storage.md): `S3_ACCESS_KEY` and `S3_SECRET_KEY` in `.env` (fake values), the API's `boto3` client, and the presigned download links (`PRESIGN_SECONDS`, 300 by default).
- [Lab 07](../../labs/07-queues-workers.md): the worker uses the same key pair to read the original image and write the thumbnail, which a real account would split into two least-privilege roles.
- [AWS 07 - ElastiCache](./07-elasticache.md) and [AWS 06 - RDS](./06-rds.md): the other half of access control is the **network** (security groups), complemented by IAM and authentication tokens.
