"""S3-trigger: zet een bestand op 'available' zodra de upload echt binnen is."""

import os
from urllib.parse import unquote_plus

import boto3

table = boto3.resource("dynamodb", region_name=os.environ["AWS_REGION"]).Table(os.environ["TABLE"])


def handler(event, context):
    for record in event["Records"]:
        obj = record["s3"]["object"]
        file_id = unquote_plus(obj["key"]).split("/")[1]  # uploads/<id>/<filename>
        table.update_item(
            Key={"id": file_id},
            UpdateExpression="SET #s = :s, size_bytes = :b",
            ConditionExpression="attribute_exists(id)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": "available", ":b": obj["size"]},
        )
