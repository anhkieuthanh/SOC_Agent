import os
import boto3
import urllib.request
import json
from botocore.client import Config
from dotenv import load_dotenv

# Load environment variables
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(ROOT_DIR, '.env'))

from backend.database.config import SyncSessionLocal
from backend.database.models import Project, VendorDocument

def cleanup():
    db = SyncSessionLocal()
    print("Connecting to database and MinIO...")
    
    # 1. Thu thập tất cả các đường dẫn MinIO hợp lệ từ DB
    valid_paths = set()
    
    # Tệp dự án
    projects = db.query(Project).all()
    for p in projects:
        if p.rfp_file_minio_path:
            valid_paths.add(p.rfp_file_minio_path.strip())
        if p.result_file_minio_path:
            valid_paths.add(p.result_file_minio_path.strip())
        if p.zip_file_minio_path:
            valid_paths.add(p.zip_file_minio_path.strip())
            
    # Tài liệu hãng
    vendor_docs = db.query(VendorDocument).all()
    valid_hindsight_ids = set()
    for doc in vendor_docs:
        if doc.minio_path:
            valid_paths.add(doc.minio_path.strip())
        if doc.hindsight_doc_id:
            valid_hindsight_ids.add(doc.hindsight_doc_id.strip())
            
    print(f"Database contains: {len(valid_paths)} valid MinIO paths, {len(valid_hindsight_ids)} valid Hindsight document IDs.")

    # 2. Kết nối tới MinIO
    s3 = boto3.client(
        's3',
        endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
        aws_access_key_id=os.getenv("MINIO_ACCESS_KEY", "minio_admin"),
        aws_secret_access_key=os.getenv("MINIO_SECRET_KEY", "minio_admin_password_123"),
        config=Config(signature_version='s3v4'),
        use_ssl=False
    )

    # Dọn dẹp MinIO
    buckets = ['vendor-docs', 'rfp-requests', 'rfp-results']
    deleted_minio_count = 0
    
    for bucket in buckets:
        try:
            res = s3.list_objects_v2(Bucket=bucket)
            if 'Contents' in res:
                for obj in res['Contents']:
                    key = obj['Key']
                    full_path = f"{bucket}/{key}"
                    
                    # Giữ lại các tệp tạm thời hoặc placeholder
                    if key == "__folder_placeholder__" or key.startswith("temp/"):
                        continue
                        
                    if full_path not in valid_paths:
                        print(f"Deleting orphan MinIO file: {full_path}")
                        s3.delete_object(Bucket=bucket, Key=key)
                        deleted_minio_count += 1
            else:
                print(f"Bucket {bucket} is empty.")
        except Exception as e:
            print(f"Error accessing bucket {bucket}: {e}")

    print(f"Cleaned up {deleted_minio_count} orphan file(s) from MinIO.")

    # 3. Dọn dẹp Hindsight
    hindsight_url = os.getenv("HINDSIGHT_API_URL", "http://127.0.0.1:8888").rstrip('/')
    hindsight_key = os.getenv("HINDSIGHT_API_KEY", "your_internal_api_key_xyz")
    
    deleted_hindsight_count = 0
    from backend.services.hindsight_client import HindsightClient, get_bank_id_for_vendor
    hindsight = HindsightClient()
    
    for vendor in ['Vertiv', 'Schneider', 'Delta', 'Cisco']:
        bank_id = get_bank_id_for_vendor(vendor)
        try:
            docs = hindsight.list_documents(bank_id)
            for item in docs.get('items', []):
                doc_id = item.get('id')
                if doc_id and doc_id not in valid_hindsight_ids:
                    print(f"Deleting orphan Hindsight document: bank={bank_id}, doc_id={doc_id}")
                    hindsight.delete_document(doc_id, bank_id)
                    deleted_hindsight_count += 1
        except Exception as e:
            print(f"Error listing hindsight bank {bank_id}: {e}")

    print(f"Cleaned up {deleted_hindsight_count} orphan document(s) from Hindsight.")
    db.close()

if __name__ == "__main__":
    cleanup()
