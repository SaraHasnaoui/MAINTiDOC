import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from backend.config import settings

DEFAULT_BUCKET = "maintidoc-docs"


def get_s3_client():
    """Retourne un client boto3 configuré pour l'API S3 de RustFS."""
    return boto3.client(
        "s3",
        endpoint_url=settings.rustfs_endpoint,
        aws_access_key_id=settings.rustfs_access_key,
        aws_secret_access_key=settings.rustfs_secret_key,
        region_name=settings.rustfs_region,
        config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=15),
    )


def ensure_bucket_exists(bucket_name: str = DEFAULT_BUCKET) -> None:
    """Crée le bucket dans RustFS s'il n'existe pas encore."""
    s3 = get_s3_client()
    try:
        s3.head_bucket(Bucket=bucket_name)
    except ClientError:
        s3.create_bucket(Bucket=bucket_name)


def upload_bytes(bucket_name: str, object_key: str, data: bytes, content_type: str) -> None:
    """Envoie un fichier (en octets) dans RustFS."""
    s3 = get_s3_client()
    ensure_bucket_exists(bucket_name)
    s3.put_object(
        Bucket=bucket_name,
        Key=object_key,
        Body=data,
        ContentType=content_type,
    )


def delete_object(bucket_name: str, object_key: str) -> None:
    """Supprime un objet dans RustFS (utile en cas de rollback PostgreSQL)."""
    s3 = get_s3_client()
    s3.delete_object(Bucket=bucket_name, Key=object_key)


def download_bytes(bucket_name: str, object_key: str) -> bytes:
    """Télécharge un objet depuis RustFS et renvoie son contenu brut (octets)."""
    s3 = get_s3_client()
    response = s3.get_object(Bucket=bucket_name, Key=object_key)
    return response["Body"].read()
