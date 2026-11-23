"""A short tour of S3 on the lab's local S3 (SeaweedFS), from inside the api container.
The credentials come from the container's environment and are never printed. Everything the script
creates lives under the prefix "tour/" and is deleted at the end."""
import os
import urllib.error
import urllib.request

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

endpoint, bucket = os.environ["S3_ENDPOINT_URL"], os.environ["S3_BUCKET"]
s3 = boto3.client(
    "s3", endpoint_url=endpoint, region_name="us-east-1",
    aws_access_key_id=os.environ["S3_ACCESS_KEY"], aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"}, connect_timeout=2, read_timeout=5,
                  retries={"max_attempts": 1}),
)

print("1) the lab's own bucket, listed like folders (Delimiter='/'):")
r = s3.list_objects_v2(Bucket=bucket, Delimiter="/")
print("   prefixes:", sorted(p["Prefix"] for p in r.get("CommonPrefixes", [])), "| objects at the top level:", len(r.get("Contents", [])))

print("2) there are no folders: only keys (names that happen to contain '/')")
for key in ("tour/a/1.txt", "tour/a/2.txt", "tour/b/3.txt", "tour/root.txt"):
    s3.put_object(Bucket=bucket, Key=key, Body=key.encode(), ContentType="text/plain", Metadata={"owner": "lab"})
flat = s3.list_objects_v2(Bucket=bucket, Prefix="tour/")
print("   Prefix='tour/' (no delimiter)  ->", [o["Key"] for o in flat["Contents"]])
tree = s3.list_objects_v2(Bucket=bucket, Prefix="tour/", Delimiter="/")
print("   Prefix='tour/', Delimiter='/'  -> sub-'folders':", [p["Prefix"] for p in tree["CommonPrefixes"]],
      "| objects here:", [o["Key"] for o in tree["Contents"]])

print("3) one object: what S3 knows about it (HEAD)")
h = s3.head_object(Bucket=bucket, Key="tour/a/1.txt")
print("   ContentLength:", h["ContentLength"], "| ContentType:", h["ContentType"], "| Metadata:", h["Metadata"],
      "| ETag:", h["ETag"], "| LastModified set:", "LastModified" in h)
print("   body read back:", s3.get_object(Bucket=bucket, Key="tour/a/1.txt")["Body"].read())

print("4) overwrite, copy, read a key that does not exist")
s3.put_object(Bucket=bucket, Key="tour/a/1.txt", Body=b"second version")
print("   after a second PUT on the same key:", s3.get_object(Bucket=bucket, Key="tour/a/1.txt")["Body"].read())
s3.copy_object(Bucket=bucket, Key="tour/copy-of-1.txt", CopySource={"Bucket": bucket, "Key": "tour/a/1.txt"})
print("   copy_object ->", s3.get_object(Bucket=bucket, Key="tour/copy-of-1.txt")["Body"].read())
try:
    s3.get_object(Bucket=bucket, Key="tour/nothing-here.txt")
except ClientError as e:
    print("   missing key ->", e.response["Error"]["Code"], "HTTP", e.response["ResponseMetadata"]["HTTPStatusCode"])

print("5) private by default: the same object without a signature")
try:
    urllib.request.urlopen(f"{endpoint}/{bucket}/tour/a/1.txt", timeout=5)
except urllib.error.HTTPError as e:
    print("   anonymous GET -> HTTP", e.code)

print("6) clean up")
keys = [o["Key"] for o in s3.list_objects_v2(Bucket=bucket, Prefix="tour/")["Contents"]]
s3.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": k} for k in keys]})
print("   deleted", len(keys), "objects; left under tour/:", s3.list_objects_v2(Bucket=bucket, Prefix="tour/")["KeyCount"])
