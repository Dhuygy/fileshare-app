"""Website: toont alle bestanden en laat ze downloaden, na inloggen."""

import hashlib
import hmac
import os
from datetime import timedelta
from pathlib import Path

import boto3
from botocore.config import Config
from flask import Flask, abort, redirect, render_template, request, session, url_for

REGION = os.environ["AWS_REGION"]
BUCKET = os.environ["BUCKET"]
TABLE = os.environ["TABLE"]
PASSWORD_PARAM = os.environ["PASSWORD_PARAM"]

version_file = Path(__file__).with_name("VERSION")
VERSION = version_file.read_text().strip() if version_file.exists() else "eerste uitrol"

s3 = boto3.client(
    "s3",
    region_name=REGION,
    endpoint_url=f"https://s3.{REGION}.amazonaws.com",
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)
table = boto3.resource("dynamodb", region_name=REGION).Table(TABLE)
PASSWORD = boto3.client("ssm", region_name=REGION).get_parameter(
    Name=PASSWORD_PARAM, WithDecryption=True
)["Parameter"]["Value"]

app = Flask(__name__)
app.config.update(
    # Afgeleid van het wachtwoord, zodat alle instances dezelfde sessies herkennen
    SECRET_KEY=hashlib.sha256(b"session:" + PASSWORD.encode()).hexdigest(),
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)


@app.before_request
def require_login():
    if request.endpoint not in ("login", "health") and not session.get("user"):
        return redirect(url_for("login"))


@app.get("/health")
def health():
    return "ok"


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if hmac.compare_digest(request.form.get("password", "").encode(), PASSWORD.encode()):
            session.permanent = True
            session["user"] = True
            return redirect(url_for("index"))
        error = "Verkeerd wachtwoord"
    return render_template("login.html", error=error), 401 if error else 200


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
def index():
    files, kwargs = [], {}
    while True:
        page = table.scan(**kwargs)
        files += [f for f in page["Items"] if f["status"] == "available"]
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    files.sort(key=lambda f: f["created_at"], reverse=True)
    return render_template("index.html", files=files, version=VERSION)


@app.get("/download/<uuid:file_id>")
def download(file_id):
    item = table.get_item(Key={"id": str(file_id)}).get("Item")
    if not item or item["status"] != "available":
        abort(404)
    url = s3.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": BUCKET,
            "Key": item["s3_key"],
            # Altijd downloaden, nooit openen in de browser
            "ResponseContentDisposition": f'attachment; filename="{item["filename"]}"',
        },
        ExpiresIn=60,
    )
    return redirect(url)
