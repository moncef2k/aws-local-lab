"""A toy IAM evaluator: the same decision order as AWS (explicit Deny > Allow > implicit deny).
It only knows Effect, Action and Resource with * wildcards. Real IAM has many more features."""
import fnmatch
import json

policy = json.loads("""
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
""")


def as_list(x):
    return x if isinstance(x, list) else [x]


def matches(stmt, action, resource):
    return (any(fnmatch.fnmatch(action, a) for a in as_list(stmt["Action"]))
            and any(fnmatch.fnmatch(resource, r) for r in as_list(stmt["Resource"])))


def decide(action, resource):
    hits = [s for s in policy["Statement"] if matches(s, action, resource)]
    if any(s["Effect"] == "Deny" for s in hits):
        return "DENY (explicit Deny: " + next(s["Sid"] for s in hits if s["Effect"] == "Deny") + ")"
    if any(s["Effect"] == "Allow" for s in hits):
        return "ALLOW (" + next(s["Sid"] for s in hits if s["Effect"] == "Allow") + ")"
    return "DENY (implicit: nothing allows it)"


requests = [
    ("s3:PutObject", "arn:aws:s3:::uploads/originals/cat.png"),
    ("s3:PutObject", "arn:aws:s3:::uploads/thumbnails/cat-128.png"),
    ("s3:GetObject", "arn:aws:s3:::uploads/thumbnails/cat-128.png"),
    ("s3:ListBucket", "arn:aws:s3:::uploads"),
    ("s3:DeleteObject", "arn:aws:s3:::uploads/originals/cat.png"),
    ("s3:GetObject", "arn:aws:s3:::other-bucket/secret.txt"),
]
for action, resource in requests:
    print(f"{action:16} {resource:46} -> {decide(action, resource)}")
