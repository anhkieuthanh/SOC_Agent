import uuid
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from backend.database.config import get_db
from backend.database.models import LlamaParseKey
from backend.services.audit_logger import log_audit_event_async

router = APIRouter()

# --- Pydantic Schema Definitions ---

class LlamaParseKeyResponse(BaseModel):
    id: uuid.UUID
    api_key_masked: str
    status: str
    rate_limit_reset_at: Optional[datetime] = None
    error_count: int
    last_used_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class AddKeyRequest(BaseModel):
    api_key: str

# --- Endpoints ---

@router.get("/api/settings/llamaparse-keys", response_model=List[LlamaParseKeyResponse])
async def list_llamaparse_keys(db: AsyncSession = Depends(get_db)):
    """Lấy danh sách tất cả API key, ẩn một phần chuỗi key để bảo mật."""
    result = await db.execute(select(LlamaParseKey).order_by(LlamaParseKey.last_used_at.desc().nulls_last()))
    keys = result.scalars().all()
    
    response = []
    for k in keys:
        # Mask key (ví dụ: "llx-abc...xyz")
        raw = k.api_key
        masked = raw
        if len(raw) > 8:
            masked = f"{raw[:6]}...{raw[-4:]}"
        else:
            masked = f"{raw[:2]}..."
            
        response.append(LlamaParseKeyResponse(
            id=k.id,
            api_key_masked=masked,
            status=k.status,
            rate_limit_reset_at=k.rate_limit_reset_at,
            error_count=k.error_count,
            last_used_at=k.last_used_at
        ))
    return response

@router.post("/api/settings/llamaparse-keys", response_model=LlamaParseKeyResponse)
async def add_llamaparse_key(payload: AddKeyRequest, db: AsyncSession = Depends(get_db)):
    """Thêm một API key mới. Tránh trùng lặp."""
    api_key_str = payload.api_key.strip()
    if not api_key_str:
        raise HTTPException(status_code=400, detail="API Key cannot be empty")
        
    # Kiểm tra trùng lặp
    existing_result = await db.execute(select(LlamaParseKey).filter(LlamaParseKey.api_key == api_key_str))
    existing = existing_result.scalars().first()
    if existing:
        raise HTTPException(status_code=409, detail="This API Key already exists in the system")
        
    new_key = LlamaParseKey(
        api_key=api_key_str,
        status="ACTIVE",
        error_count=0
    )
    db.add(new_key)
    await db.commit()
    await db.refresh(new_key)
    
    # Ghi audit log
    masked = api_key_str
    if len(api_key_str) > 8:
        masked = f"{api_key_str[:6]}...{api_key_str[-4:]}"
    await log_audit_event_async(
        db,
        event_type="ADD_LLAMAPARSE_KEY",
        severity="INFO",
        message=f"Added LlamaParse API Key: {masked}"
    )
    
    return LlamaParseKeyResponse(
        id=new_key.id,
        api_key_masked=masked,
        status=new_key.status,
        rate_limit_reset_at=new_key.rate_limit_reset_at,
        error_count=new_key.error_count,
        last_used_at=new_key.last_used_at
    )

@router.delete("/api/settings/llamaparse-keys/{key_id}")
async def delete_llamaparse_key(key_id: str, db: AsyncSession = Depends(get_db)):
    """Xóa một API key khỏi hệ thống."""
    try:
        key_uuid = uuid.UUID(key_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid key UUID format")
        
    result = await db.execute(select(LlamaParseKey).filter(LlamaParseKey.id == key_uuid))
    key_record = result.scalars().first()
    if not key_record:
        raise HTTPException(status_code=404, detail="API Key not found")
        
    masked = key_record.api_key
    if len(masked) > 8:
        masked = f"{masked[:6]}...{masked[-4:]}"
    else:
        masked = f"{masked[:2]}..."
        
    await db.delete(key_record)
    await db.commit()
    
    await log_audit_event_async(
        db,
        event_type="DELETE_LLAMAPARSE_KEY",
        severity="INFO",
        message=f"Deleted LlamaParse API Key: {masked}"
    )
    
    return {"status": "deleted", "message": f"Successfully deleted API Key {masked}"}
