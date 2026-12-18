import importlib
import json

import boto3
import pytest
from moto import mock_aws

REGION = "eu-north-1"
KEY = "test-sleutel"


@pytest.fixture
def aws(monkeypatch):
    for name, value in {
        "AWS_REGION": REGION,
        "AWS_DEFAULT_REGION": REGION,
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "BUCKET": "test-bucket",
        "TABLE": "test-table",
        "API_KEY_PARAM": "/test/api-key",
    }.items():
        monkeypatch.setenv(name, value)

    with mock_aws():
        table = boto3.resource("dynamodb").create_table(
            TableName="test-table",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        boto3.client("ssm").put_parameter(Name="/test/api-key", Value=KEY, Type="SecureString")

        import confirm
        import upload

        importlib.reload(upload)
        importlib.reload(confirm)
        yield upload, confirm, table


def post(upload, body, key=KEY):
    return upload.handler({"headers": {"x-api-key": key}, "body": json.dumps(body)}, None)


def test_upload_geeft_url_en_bewaart_metadata(aws):
    upload, _, table = aws
    res = post(upload, {"filename": "cv.pdf", "description": "Mijn cv"})
    body = json.loads(res["body"])
    item = table.get_item(Key={"id": body["id"]})["Item"]

    assert res["statusCode"] == 201
    assert body["upload"]["url"].startswith("https://test-bucket.s3.eu-north-1.amazonaws.com")
    assert body["upload"]["fields"]["key"] == f"uploads/{body['id']}/cv.pdf"
    assert (item["filename"], item["description"], item["status"]) == ("cv.pdf", "Mijn cv", "pending")


@pytest.mark.parametrize("key", ["", "fout", "é"])
def test_zonder_juiste_sleutel_geen_toegang(aws, key):
    upload, _, table = aws
    assert post(upload, {"filename": "a.txt", "description": "x"}, key)["statusCode"] == 401
    assert table.scan()["Count"] == 0


@pytest.mark.parametrize(
    "body",
    [{}, [], "tekst", {"filename": "a.txt"}, {"filename": "", "description": "x"},
     {"filename": 5, "description": "x"}, {"filename": "a.txt", "description": "x" * 501}],
)
def test_foute_invoer_wordt_geweigerd(aws, body):
    upload, _, _ = aws
    assert post(upload, body)["statusCode"] == 400


def test_pad_in_bestandsnaam_wordt_verwijderd(aws):
    upload, _, _ = aws
    assert upload.safe_name("../../etc/passwd") == "passwd"
    assert upload.safe_name("C:\\map\\mijn cv.pdf") == "mijn_cv.pdf"


def test_s3_event_zet_bestand_op_available(aws):
    upload, confirm, table = aws
    file_id = json.loads(post(upload, {"filename": "a.txt", "description": "x"})["body"])["id"]
    event = {"Records": [{"s3": {"object": {"key": f"uploads/{file_id}/a.txt", "size": 12}}}]}
    confirm.handler(event, None)

    item = table.get_item(Key={"id": file_id})["Item"]
    assert (item["status"], item["size_bytes"]) == ("available", 12)
