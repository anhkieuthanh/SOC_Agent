import os
import pytest
import psycopg2
import boto3
import urllib.request
from urllib.error import URLError
from dotenv import load_dotenv

load_dotenv()

def test_postgres_connection():
    """Kiểm tra kết nối DB và sự tồn tại của pgvector"""
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5433"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME")
    )
    cur = conn.cursor()
    cur.execute("SELECT 1;")
    assert cur.fetchone()[0] == 1
    
    cur.execute("SELECT * FROM pg_extension WHERE extname = 'vector';")
    ext = cur.fetchone()
    assert ext is not None, "Extension pgvector is not installed!"
    cur.close()
    conn.close()

def test_minio_connection():
    """Kiểm tra kết nối S3 MinIO bằng boto3"""
    s3 = boto3.client(
        's3',
        endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
        aws_access_key_id=os.getenv("MINIO_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("MINIO_SECRET_KEY")
    )
    # Test tạo bucket tạm
    bucket_name = "test-infra-connection-bucket"
    s3.create_bucket(Bucket=bucket_name)
    s3.delete_bucket(Bucket=bucket_name)

def test_hindsight_api_health():
    """Kiểm tra healthcheck Hindsight Server"""
    api_url = f"{os.getenv('HINDSIGHT_API_URL', 'http://127.0.0.1:8000')}/health"
    req = urllib.request.Request(api_url)
    req.add_header("Authorization", f"Bearer {os.getenv('HINDSIGHT_API_KEY')}")
    try:
        with urllib.request.urlopen(req) as response:
            assert response.status == 200
    except URLError as e:
        pytest.fail(f"Could not connect to Hindsight: {e}")
