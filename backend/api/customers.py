import uuid
import re
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Form
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete

from backend.database.config import get_db
from backend.database.models import Customer, Project
from backend.services.hindsight_client import HindsightClient

router = APIRouter()

# --- Pydantic Schema Definitions ---
class CustomerCreateRequest(BaseModel):
    name: str

class ProjectBriefResponse(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    created_at: datetime
    api_cost: float
    api_cost_llm: float
    api_cost_embedding: float
    api_cost_rerank: float

    model_config = ConfigDict(from_attributes=True)

class HindsightDocResponse(BaseModel):
    id: str
    memory_unit_count: int
    created_at: str
    original_text_preview: Optional[str] = None

class CustomerDetailResponse(BaseModel):
    id: uuid.UUID
    name: str
    hindsight_bank_id: str
    created_at: datetime
    projects: List[ProjectBriefResponse]
    documents: List[HindsightDocResponse]

class CustomerListResponse(BaseModel):
    id: uuid.UUID
    name: str
    hindsight_bank_id: str
    created_at: datetime
    project_count: int
    document_count: int
    last_interaction_at: datetime

# --- Helpers ---
def get_bank_id_for_customer(customer_name: str) -> str:
    """Tạo slug và sinh bank_id cho Customer."""
    slug = re.sub(r'[^a-zA-Z0-9_-]+', '-', customer_name.lower()).strip('-')
    if not slug:
        slug = "unnamed"
    return f"customer-{slug}"

# --- Endpoints ---

@router.get("/api/customers", response_model=List[CustomerListResponse])
async def get_customers(db: AsyncSession = Depends(get_db)):
    """Lấy danh sách tất cả khách hàng kèm số lượng dự án, số tài liệu và ngày tương tác cuối."""
    result = await db.execute(select(Customer).order_by(Customer.name.asc()))
    customers = result.scalars().all()
    
    hindsight = HindsightClient()
    response_list = []
    
    for customer in customers:
        # 1. Đếm số dự án
        proj_count_res = await db.execute(
            select(func.count(Project.id)).filter(Project.customer_id == customer.id)
        )
        project_count = proj_count_res.scalar() or 0
        
        # 2. Lấy ngày tương tác cuối (max của dự án hoặc ngày tạo customer)
        last_proj_res = await db.execute(
            select(func.max(Project.created_at)).filter(Project.customer_id == customer.id)
        )
        last_proj_date = last_proj_res.scalar()
        last_interaction = last_proj_date if last_proj_date else customer.created_at
        
        # 3. Lấy số lượng tài liệu từ Hindsight
        doc_count = 0
        try:
            hindsight_res = hindsight.list_documents(customer.hindsight_bank_id)
            doc_count = hindsight_res.get("total", 0)
        except Exception as e:
            print(f"Warning: Failed to fetch document count for {customer.hindsight_bank_id}: {e}")
            
        response_list.append(CustomerListResponse(
            id=customer.id,
            name=customer.name,
            hindsight_bank_id=customer.hindsight_bank_id,
            created_at=customer.created_at,
            project_count=project_count,
            document_count=doc_count,
            last_interaction_at=last_interaction
        ))
        
    return response_list

@router.post("/api/customers", response_model=CustomerListResponse)
async def create_customer(payload: CustomerCreateRequest, db: AsyncSession = Depends(get_db)):
    """Tạo mới một khách hàng và khởi tạo bank tương ứng trên Hindsight."""
    # Kiểm tra tên trùng lặp
    existing_res = await db.execute(select(Customer).filter(Customer.name == payload.name))
    if existing_res.scalars().first():
        raise HTTPException(status_code=409, detail="Tên khách hàng đã tồn tại trên hệ thống")
        
    bank_id = get_bank_id_for_customer(payload.name)
    
    # Tạo bank trên Hindsight
    try:
        hindsight = HindsightClient()
        hindsight.create_bank(bank_id)
    except Exception as e:
        print(f"Warning: Hindsight bank initialization returned message: {e}")
        
    customer = Customer(
        name=payload.name,
        hindsight_bank_id=bank_id
    )
    db.add(customer)
    await db.commit()
    await db.refresh(customer)
    
    return CustomerListResponse(
        id=customer.id,
        name=customer.name,
        hindsight_bank_id=customer.hindsight_bank_id,
        created_at=customer.created_at,
        project_count=0,
        document_count=0,
        last_interaction_at=customer.created_at
    )

@router.get("/api/customers/{customer_id}", response_model=CustomerDetailResponse)
async def get_customer_detail(customer_id: str, db: AsyncSession = Depends(get_db)):
    """Lấy chi tiết thông tin khách hàng, các dự án liên quan và tri thức đã học."""
    try:
        cust_uuid = uuid.UUID(customer_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Mã khách hàng không đúng định dạng")
        
    customer_res = await db.execute(select(Customer).filter(Customer.id == cust_uuid))
    customer = customer_res.scalars().first()
    if not customer:
        raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng")
        
    # Lấy danh sách dự án
    proj_res = await db.execute(
        select(Project).filter(Project.customer_id == customer.id).order_by(Project.created_at.desc())
    )
    projects = proj_res.scalars().all()
    
    # Lấy tài liệu từ Hindsight
    hindsight = HindsightClient()
    documents_list = []
    try:
        hindsight_res = hindsight.list_documents(customer.hindsight_bank_id)
        items = hindsight_res.get("items", [])
        for doc in items:
            orig_text = doc.get("original_text", "")
            preview = orig_text[:200] + "..." if len(orig_text) > 200 else orig_text
            documents_list.append(HindsightDocResponse(
                id=doc.get("id"),
                memory_unit_count=doc.get("memory_unit_count", 0),
                created_at=doc.get("created_at", ""),
                original_text_preview=preview
            ))
    except Exception as e:
        print(f"Warning: Failed to fetch documents list from Hindsight: {e}")
        
    return CustomerDetailResponse(
        id=customer.id,
        name=customer.name,
        hindsight_bank_id=customer.hindsight_bank_id,
        created_at=customer.created_at,
        projects=[
            ProjectBriefResponse(
                id=p.id,
                name=p.name,
                status=p.status,
                created_at=p.created_at,
                api_cost=float(p.api_cost),
                api_cost_llm=float(p.api_cost_llm or 0.0),
                api_cost_embedding=float(p.api_cost_embedding or 0.0),
                api_cost_rerank=float(p.api_cost_rerank or 0.0)
            ) for p in projects
        ],
        documents=documents_list
    )

@router.delete("/api/customers/{customer_id}")
async def delete_customer(customer_id: str, db: AsyncSession = Depends(get_db)):
    """Xóa khách hàng. Chặn nếu khách hàng đang có dự án thầu liên kết."""
    try:
        cust_uuid = uuid.UUID(customer_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Mã khách hàng không đúng định dạng")
        
    customer_res = await db.execute(select(Customer).filter(Customer.id == cust_uuid))
    customer = customer_res.scalars().first()
    if not customer:
        raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng")
        
    # Kiểm tra liên kết dự án
    proj_check_res = await db.execute(
        select(Project.id).filter(Project.customer_id == customer.id).limit(1)
    )
    if proj_check_res.scalars().first() is not None:
        raise HTTPException(
            status_code=400,
            detail="Không thể xóa khách hàng đang có dự án thầu liên kết."
        )
        
    await db.execute(delete(Customer).filter(Customer.id == customer.id))
    await db.commit()
    
    return {"status": "deleted", "message": "Xóa khách hàng thành công"}
