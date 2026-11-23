"""Who are you, and what may you do? Tried on the lab's local S3 (SeaweedFS), from inside the api container.
The credentials come from the container's environment and are never printed."""
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

endpoint = os.environ["S3_ENDPOINT_URL"]
bucket = os.environ["S3_BUCKET"]
key_id, secret = os.environ["S3_ACCESS_KEY"], os.environ["S3_SECRET_KEY"]


def client(k, s, region="us-east-1"):
    return boto3.client(
        "s3", endpoint_url=endpoint, aws_access_key_id=k, aws_secret_access_key=s, region_name=region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=2, read_timeout=5, retries={"max_attempts": 1}),
    )


def try_list(label, c):
    try:
        c.list_objects_v2(Bucket=bucket, MaxKeys=1)
        print(f"  {label:44} -> allowed")
    except ClientError as e:
        print(f"  {label:44} -> {e.response['Error']['Code']} (HTTP {e.response['ResponseMetadata']['HTTPStatusCode']})")


def http_status(url):
    try:
        return urllib.request.urlopen(url, timeout=5).status
    except urllib.error.HTTPError as e:
        return e.code


print("1) authentication: who is asking? (list the bucket)")
good = client(key_id, secret)
try_list("right access key + right secret", good)
try_list("right access key + WRONG secret", client(key_id, "x" * 40))
try_list("unknown access key", client("AKIAUNKNOWN000000000", secret))
print(f"  {'no credentials at all (anonymous request)':44} -> HTTP {http_status(f'{endpoint}/{bucket}?list-type=2')}")

print("2) the region is part of the signature")
try_list("signed for region us-east-1 (the lab's)", client(key_id, secret, "us-east-1"))
try_list("signed for region eu-west-1", client(key_id, secret, "eu-west-1"))

print("3) a presigned URL (a signed permission valid for 3 seconds)")
good.put_object(Bucket=bucket, Key="iam-demo/a.txt", Body=b"a")
good.put_object(Bucket=bucket, Key="iam-demo/b.txt", Body=b"b")
url = good.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": "iam-demo/a.txt"}, ExpiresIn=3)
q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
print("  query parameters:", sorted(q))
print("  credential scope (date/region/service/type):", q["X-Amz-Credential"][0].split("/", 1)[1], "| expires in:", q["X-Amz-Expires"][0], "s")
print(f"  {'the URL as issued':44} -> HTTP {http_status(url)}")
bad_sig = url[:-1] + ("0" if url[-1] != "0" else "1")
print(f"  {'one character of the signature changed':44} -> HTTP {http_status(bad_sig)}")
other = url.replace("iam-demo/a.txt", "iam-demo/b.txt")
print(f"  {'same signature, another object':44} -> HTTP {http_status(other)}")
time.sleep(4)
print(f"  {'the URL as issued, 4 seconds later':44} -> HTTP {http_status(url)}")
good.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": "iam-demo/a.txt"}, {"Key": "iam-demo/b.txt"}]})
