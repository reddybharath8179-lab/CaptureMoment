import boto3

AWS_REGION = "ap-south-1"

dynamodb = boto3.resource(
    'dynamodb',
    region_name=AWS_REGION
)

sns = boto3.client(
    'sns',
    region_name=AWS_REGION
)