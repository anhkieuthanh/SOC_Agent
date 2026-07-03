import os
from datetime import datetime, timedelta
from typing import Optional
from sqlalchemy.orm import Session
from backend.database.models import LlamaParseKey

class LlamaParseKeyManager:
    """Bộ quản lý xoay vòng API key của LlamaParse.
    
    Tự động chọn khóa hoạt động có tỉ lệ lỗi ít nhất, xử lý kiệt sức khóa
    và tự động khôi phục các khóa đã hết thời hạn khóa (Rate Limit Penalty).
    """
    
    def __init__(self, db: Session):
        self.db = db

    def get_active_key(self) -> Optional[str]:
        """Lấy khóa LlamaParse ACTIVE khả dụng tốt nhất.
        
        Trước khi truy vấn, phương thức này tự động khôi phục trạng thái
        các khóa EXHAUSTED có thời gian rate_limit_reset_at đã qua.
        """
        now = datetime.utcnow()
        
        # 1. Tự động khôi phục các khóa kiệt sức đã hết thời gian phạt
        expired_exhausted_keys = (
            self.db.query(LlamaParseKey)
            .filter(
                LlamaParseKey.status == "EXHAUSTED",
                LlamaParseKey.rate_limit_reset_at <= now
            )
            .all()
        )
        
        for key_record in expired_exhausted_keys:
            key_record.status = "ACTIVE"
            key_record.rate_limit_reset_at = None
            key_record.error_count = 0  # Reset lại bộ đếm lỗi khi được khôi phục
            
        if expired_exhausted_keys:
            self.db.commit()

        # 2. Lấy khóa ACTIVE có số lần lỗi (error_count) thấp nhất
        best_key = (
            self.db.query(LlamaParseKey)
            .filter(LlamaParseKey.status == "ACTIVE")
            .order_by(LlamaParseKey.error_count.asc())
            .first()
        )
        
        if best_key:
            best_key.last_used_at = now
            self.db.commit()
            return best_key.api_key
            
        return None

    def report_error(self, api_key: str) -> None:
        """Ghi nhận khóa gặp lỗi và tăng error_count."""
        if not api_key:
            return
            
        key_record = (
            self.db.query(LlamaParseKey)
            .filter(LlamaParseKey.api_key == api_key)
            .first()
        )
        
        if key_record:
            key_record.error_count += 1
            self.db.commit()

    def mark_exhausted(self, api_key: str, reset_in_seconds: int = 3600) -> None:
        """Đánh dấu khóa đã kiệt sức (429 Rate Limit) và thiết lập thời điểm khôi phục."""
        if not api_key:
            return
            
        key_record = (
            self.db.query(LlamaParseKey)
            .filter(LlamaParseKey.api_key == api_key)
            .first()
        )
        
        if key_record:
            key_record.status = "EXHAUSTED"
            key_record.rate_limit_reset_at = datetime.utcnow() + timedelta(seconds=reset_in_seconds)
            self.db.commit()
