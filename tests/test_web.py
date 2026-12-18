import importlib.util
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

REGION = "eu-north-1"
ID_OK = "11111111-1111-1111-1111-111111111111"
ID_PENDING = "22222222-2222-2222-2222-222222222222"


@pytest.fixture
def client(monkeypatch):
    for name, value in {
        "AWS_REGION": REGION,
        "AWS_DEFAULT_REGION": REGION,
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "BUCKET": "test-bucket",
        "TABLE": "test-table",
        "PASSWORD_PARAM": "/test/web-password",
    }.items():
        monkeypatch.setenv(name, value)

    with mock_aws():
        table = boto3.resource("dynamodb").create_table(
            TableName="test-table",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        for file_id, name, status in ((ID_OK, "cv.pdf", "available"), (ID_PENDING, "half.pdf", "pending")):
            table.put_item(Item={
                "id": file_id, "filename": name, "description": "<b>test</b>", "status": status,
                "s3_key": f"uploads/{file_id}/{name}", "created_at": "2026-12-18T10:00:00+00:00", "size_bytes": 2048,
            })
        boto3.client("ssm").put_parameter(Name="/test/web-password", Value="geheim", Type="SecureString")

        path = Path(__file__).parents[1] / "web" / "app.py"
        spec = importlib.util.spec_from_file_location("webapp", path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, "webapp", module)  # zodat Flask de templates vindt
        spec.loader.exec_module(module)
        yield module.app.test_client()


def login(client, password="geheim"):
    return client.post("/login", data={"password": password}, base_url="https://localhost")


def get(client, path):
    return client.get(path, base_url="https://localhost")


def test_health_zonder_login(client):
    assert get(client, "/health").status_code == 200


@pytest.mark.parametrize("path", ["/", f"/download/{ID_OK}"])
def test_zonder_login_geen_toegang(client, path):
    res = get(client, path)
    assert (res.status_code, res.location) == (302, "/login")


def test_verkeerd_wachtwoord(client):
    assert login(client, "fout").status_code == 401
    assert get(client, "/").status_code == 302


def test_lijst_toont_alleen_beschikbare_bestanden(client):
    login(client)
    html = get(client, "/").text
    assert "cv.pdf" in html and "half.pdf" not in html
    assert "<b>test</b>" not in html  # beschrijving wordt ge-escaped


def test_download_geeft_tijdelijke_s3_link(client):
    login(client)
    res = get(client, f"/download/{ID_OK}")
    assert res.status_code == 302
    assert res.location.startswith("https://test-bucket.s3.eu-north-1.amazonaws.com/uploads/")
    assert "X-Amz-Expires=60" in res.location


def test_onvolledige_upload_niet_te_downloaden(client):
    login(client)
    assert get(client, f"/download/{ID_PENDING}").status_code == 404
