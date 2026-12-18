"""POST /files: registreert een bestand en geeft een tijdelijke upload-URL terug."""

import base64
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache

import boto3
from botocore.config import Config

REGION = os.environ["AWS_REGION"]
BUCKET = os.environ["BUCKET"]
TABLE = os.environ["TABLE"]
API_KEY_PARAM = os.environ["API_KEY_PARAM"]
MAX_BYTES = int(os.environ.get("MAX_BYTES", 50 * 1024 * 1024))
URL_TTL = 300  # seconden

# Regionaal endpoint: anders stuurt S3 een nieuwe bucket door en faalt de upload.
s3 = boto3.client(
    "s3",
    region_name=REGION,
    endpoint_url=f"https://s3.{REGION}.amazonaws.com",
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)
table = boto3.resource("dynamodb", region_name=REGION).Table(TABLE)
ssm = boto3.client("ssm", region_name=REGION)


@lru_cache(maxsize=1)
def api_key():
    """Haalt de sleutel één keer per Lambda-container op."""
    return ssm.get_parameter(Name=API_KEY_PARAM, WithDecryption=True)["Parameter"]["Value"]


def response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def safe_name(name):
    """Houdt alleen de bestandsnaam over, zonder pad of vreemde tekens."""
    name = re.split(r"[\\/]", name)[-1]
    return re.sub(r"[^A-Za-z0-9._-]", "_", name).lstrip(".")[:200]


def handler(event, context):
    given = event.get("headers", {}).get("x-api-key", "")
    if not hmac.compare_digest(given.encode(), api_key().encode()):
        return response(401, {"error": "ongeldige of ontbrekende x-api-key"})

    try:
        raw = event.get("body") or ""
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw)
        data = json.loads(raw)
        filename = data["filename"]
        description = data["description"]
    except (ValueError, KeyError, TypeError):
        return response(400, {"error": "stuur JSON met filename en description"})

    if not isinstance(filename, str) or not isinstance(description, str):
        return response(400, {"error": "filename en description moeten tekst zijn"})
    filename = safe_name(filename)
    if not filename or len(description) > 500:
        return response(400, {"error": "ongeldige filename, of description langer dan 500 tekens"})

    file_id = str(uuid.uuid4())
    key = f"uploads/{file_id}/{filename}"
    upload = s3.generate_presigned_post(
        BUCKET,
        key,
        Conditions=[["content-length-range", 1, MAX_BYTES]],
        ExpiresIn=URL_TTL,
    )
    table.put_item(
        Item={
            "id": file_id,
            "filename": filename,
            "description": description,
            "s3_key": key,
            "status": "pending",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    )
    return response(201, {"id": file_id, "upload": upload})
