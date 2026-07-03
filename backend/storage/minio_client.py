import io
import zipfile
from typing import Tuple
import boto3
from botocore.client import Config
from botocore.exceptions import ClientError, ConnectTimeoutError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception

def is_retryable_exception(exception: Exception) -> bool:
    """Bộ lọc xác định các ngoại lệ cần retry. Không retry các lỗi Client 404 (NoSuchKey/NoSuchBucket)."""
    if isinstance(exception, (ConnectTimeoutError, ConnectionError)):
        return True
    if isinstance(exception, ClientError):
        error_code = exception.response.get('Error', {}).get('Code', '')
        # Nếu là lỗi tệp/bucket không tồn tại thì KHÔNG retry
        if error_code in ('NoSuchKey', 'NoSuchBucket', '404', '403'):
            return False
        return True
    return False

class MinIOStorage:
    def __init__(self, endpoint_url: str, access_key: str, secret_key: str, secure: bool = False):
        self.s3_client = boto3.client(
            's3',
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(signature_version='s3v4'),
            use_ssl=secure
        )
        self._ensure_buckets()

    def _ensure_buckets(self):
        # Đảm bảo các bucket cần thiết luôn tồn tại
        buckets = ['vendor-docs', 'rfp-requests', 'rfp-results']
        for bucket in buckets:
            try:
                self.s3_client.head_bucket(Bucket=bucket)
            except ClientError as e:
                error_code = e.response.get('Error', {}).get('Code')
                if error_code in ('404', 'NoSuchBucket'):
                    self.s3_client.create_bucket(Bucket=bucket)
                else:
                    raise

    @retry(
        retry=retry_if_exception(is_retryable_exception),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True
    )
    def upload_file(self, bucket_name: str, object_key: str, file_data: bytes, content_type: str) -> Tuple[str, str]:
        """Tải tệp tin lên MinIO và gán Metadata ContentType chính xác"""
        self.s3_client.put_object(
            Bucket=bucket_name,
            Key=object_key,
            Body=file_data,
            ContentType=content_type
        )
        return bucket_name, object_key

    @retry(
        retry=retry_if_exception(is_retryable_exception),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True
    )
    def download_file(self, bucket_name: str, object_key: str) -> bytes:
        """Tải tệp tin từ MinIO"""
        response = self.s3_client.get_object(Bucket=bucket_name, Key=object_key)
        return response['Body'].read()

    @retry(
        retry=retry_if_exception(is_retryable_exception),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True
    )
    def delete_file(self, bucket_name: str, object_key: str):
        """Xóa tệp tin khỏi MinIO (idempotent)"""
        self.s3_client.delete_object(Bucket=bucket_name, Key=object_key)

    def zip_files(self, files_to_zip: dict[str, bytes]) -> bytes:
        """Nén danh sách tệp tin (dict name:bytes) thành tệp ZIP nhị phân trong bộ đệm bytes"""
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for filename, data in files_to_zip.items():
                zip_file.writestr(filename, data)
        return zip_buffer.getvalue()
