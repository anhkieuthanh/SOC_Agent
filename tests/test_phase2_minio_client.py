import os
import pytest
from dotenv import load_dotenv

load_dotenv()

def test_minio_storage_operations():
    from backend.storage.minio_client import MinIOStorage
    
    storage = MinIOStorage(
        endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
        access_key=os.getenv("MINIO_ACCESS_KEY"),
        secret_key=os.getenv("MINIO_SECRET_KEY"),
        secure=False
    )
    
    bucket = "rfp-requests"
    key = "test_key.txt"
    data = b"Hello, MinIO!"
    
    # Upload tệp tin lên bucket
    bucket_res, key_res = storage.upload_file(bucket, key, data, "text/plain")
    assert bucket_res == bucket
    assert key_res == key
    
    # Tải tệp xuống và kiểm tra nội dung
    downloaded = storage.download_file(bucket, key)
    assert downloaded == data
    
    # Nén tệp ZIP từ bộ đệm bytes
    files_to_zip = {
        "file1.txt": b"Content 1",
        "file2.txt": b"Content 2"
    }
    zip_bytes = storage.zip_files(files_to_zip)
    assert len(zip_bytes) > 0
    
    # Xóa tệp tin
    storage.delete_file(bucket, key)
    
    # Tải lại tệp tin đã xóa phải báo lỗi ClientError (vì tệp không tồn tại)
    from botocore.exceptions import ClientError
    with pytest.raises(ClientError):
        storage.download_file(bucket, key)
