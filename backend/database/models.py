import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Numeric, DateTime, Boolean, ForeignKey, TEXT, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from backend.database.config import Base

class Project(Base):
    __tablename__ = "projects"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    customer_id = Column(Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False)
    status = Column(String(50), default="PROCESSING")
    created_at = Column(DateTime, default=datetime.utcnow)
    elapsed_time_seconds = Column(Integer, nullable=True)
    api_cost = Column(Numeric(10, 4), default=0.0000)
    api_cost_llm = Column(Numeric(10, 4), default=0.0000)
    api_cost_embedding = Column(Numeric(10, 4), default=0.0000)
    api_cost_rerank = Column(Numeric(10, 4), default=0.0000)
    rfp_file_minio_path = Column(String(512), nullable=True)
    rfp_original_filename = Column(String(512), nullable=True)
    result_file_minio_path = Column(String(512), nullable=True)
    zip_file_minio_path = Column(String(512), nullable=True)
    total_rows = Column(Integer, default=0)
    processed_rows = Column(Integer, default=0)
    target_vendor = Column(String(100), nullable=True)
    target_models = Column(String(512), nullable=True)
    column_mapping = Column(JSONB, nullable=True)

    customer = relationship("Customer", back_populates="projects")
    requirements = relationship("ProjectRequirement", back_populates="project", cascade="all, delete-orphan")

    @property
    def customer_name(self) -> str:
        return self.customer.name if self.customer else ""

    @customer_name.setter
    def customer_name(self, name: str):
        import re
        slug = re.sub(r'[^a-zA-Z0-9_-]+', '-', name.lower()).strip('-')
        self.customer = Customer(
            name=name,
            hindsight_bank_id=f"customer-{slug}" if slug else "customer-generic"
        )


class ProjectRequirement(Base):
    __tablename__ = "project_requirements"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id = Column(Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    requirement_text = Column(TEXT, nullable=False)
    compliance_status = Column(String(50), nullable=True)
    approval_status = Column(String(50), default="PENDING", nullable=False)
    response_text = Column(TEXT, nullable=True)
    requirement_spec = Column(TEXT, nullable=True)
    bid_spec = Column(TEXT, nullable=True)
    reference_text = Column(TEXT, nullable=True)
    current_version = Column(Integer, default=1)
    row_index = Column(Integer, nullable=False)
    sheet_name = Column(String(100), nullable=True)
    table_index = Column(Integer, nullable=True)
    coordinate_metadata = Column(JSONB, nullable=True)
    processing_log = Column(TEXT, nullable=True)
    translated_query = Column(String(512), nullable=True)

    project = relationship("Project", back_populates="requirements")
    history = relationship("RequirementHistory", back_populates="requirement", cascade="all, delete-orphan")
    references = relationship("RequirementReference", back_populates="requirement", cascade="all, delete-orphan")

class RequirementHistory(Base):
    __tablename__ = "requirement_history"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    requirement_id = Column(Uuid, ForeignKey("project_requirements.id", ondelete="CASCADE"), nullable=False)
    version_number = Column(Integer, nullable=False)
    compliance_status = Column(String(50), nullable=False)
    approval_status = Column(String(50), default="PENDING", nullable=False)
    response_text = Column(TEXT, nullable=False)
    requirement_spec = Column(TEXT, nullable=True)
    bid_spec = Column(TEXT, nullable=True)
    reference_text = Column(TEXT, nullable=True)
    processing_log = Column(TEXT, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)
    updated_by = Column(String(100), nullable=False) # NOT NULL

    requirement = relationship("ProjectRequirement", back_populates="history")

class VendorDocument(Base):
    __tablename__ = "vendor_documents"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    vendor_name = Column(String(100), nullable=False)
    document_name = Column(String(255), nullable=False)
    minio_path = Column(String(512), nullable=False)
    hindsight_doc_id = Column(String(100), nullable=True)  # Nullable: chưa có khi đang PENDING/PROCESSING
    file_hash = Column(String(64), nullable=False)
    is_archived = Column(Boolean, default=False)
    ingestion_status = Column(String(50), default="PENDING")  # PENDING, PROCESSING, COMPLETED, FAILED
    progress_step = Column(String(100), default="Chờ xử lý")
    ingestion_error = Column(TEXT, nullable=True)  # Chi tiết lỗi nếu FAILED
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    content_hash = Column(String(64), nullable=True)

    references = relationship("RequirementReference", back_populates="vendor_document")

class RequirementReference(Base):
    __tablename__ = "requirement_references"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    requirement_id = Column(Uuid, ForeignKey("project_requirements.id", ondelete="CASCADE"), nullable=False)
    vendor_document_id = Column(Uuid, ForeignKey("vendor_documents.id", ondelete="RESTRICT"), nullable=False) # ON DELETE RESTRICT
    created_at = Column(DateTime, default=datetime.utcnow)

    requirement = relationship("ProjectRequirement", back_populates="references")
    vendor_document = relationship("VendorDocument", back_populates="references")

class LlamaParseKey(Base):
    __tablename__ = "llamaparse_keys"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    api_key = Column(String(255), unique=True, nullable=False)
    status = Column(String(50), default="ACTIVE")
    rate_limit_reset_at = Column(DateTime, nullable=True)
    error_count = Column(Integer, default=0)
    last_used_at = Column(DateTime, nullable=True)

class SystemAuditLog(Base):
    __tablename__ = "system_audit_logs"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    event_type = Column(String(100), nullable=False)
    severity = Column(String(20), default="INFO")
    message = Column(TEXT, nullable=False)
    details = Column(JSONB, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Customer(Base):
    __tablename__ = "customers"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    name = Column(String(255), unique=True, nullable=False)
    hindsight_bank_id = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    projects = relationship("Project", back_populates="customer")

class DictionaryTerm(Base):
    __tablename__ = "dictionary_terms"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id = Column(Uuid, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    vietnamese_term = Column(String(255), unique=True, nullable=False)
    english_translation = Column(String(255), nullable=False)
    is_approved = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
