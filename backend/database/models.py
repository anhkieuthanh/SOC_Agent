import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Numeric, DateTime, Boolean, ForeignKey, TEXT
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from backend.database.config import Base

class Project(Base):
    __tablename__ = "projects"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    customer_name = Column(String(255), nullable=False)
    status = Column(String(50), default="PROCESSING")
    created_at = Column(DateTime, default=datetime.utcnow)
    elapsed_time_seconds = Column(Integer, nullable=True)
    api_cost = Column(Numeric(10, 4), default=0.0000)
    rfp_file_minio_path = Column(String(512), nullable=True)
    result_file_minio_path = Column(String(512), nullable=True)
    zip_file_minio_path = Column(String(512), nullable=True)
    total_rows = Column(Integer, default=0)
    processed_rows = Column(Integer, default=0)

    requirements = relationship("ProjectRequirement", back_populates="project", cascade="all, delete-orphan")

class ProjectRequirement(Base):
    __tablename__ = "project_requirements"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    requirement_text = Column(TEXT, nullable=False)
    compliance_status = Column(String(50), nullable=True)
    response_text = Column(TEXT, nullable=True)
    current_version = Column(Integer, default=1)
    row_index = Column(Integer, nullable=False)
    sheet_name = Column(String(100), nullable=True)
    table_index = Column(Integer, nullable=True)
    coordinate_metadata = Column(JSONB, nullable=True)

    project = relationship("Project", back_populates="requirements")
    history = relationship("RequirementHistory", back_populates="requirement", cascade="all, delete-orphan")
    references = relationship("RequirementReference", back_populates="requirement", cascade="all, delete-orphan")

class RequirementHistory(Base):
    __tablename__ = "requirement_history"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    requirement_id = Column(UUID(as_uuid=True), ForeignKey("project_requirements.id", ondelete="CASCADE"), nullable=False)
    version_number = Column(Integer, nullable=False)
    compliance_status = Column(String(50), nullable=False)
    response_text = Column(TEXT, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow)
    updated_by = Column(String(100), nullable=False) # NOT NULL

    requirement = relationship("ProjectRequirement", back_populates="history")

class VendorDocument(Base):
    __tablename__ = "vendor_documents"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vendor_name = Column(String(100), nullable=False)
    document_name = Column(String(255), nullable=False)
    minio_path = Column(String(512), nullable=False)
    hindsight_doc_id = Column(String(100), nullable=False)
    file_hash = Column(String(64), nullable=False)
    is_archived = Column(Boolean, default=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    references = relationship("RequirementReference", back_populates="vendor_document")

class RequirementReference(Base):
    __tablename__ = "requirement_references"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    requirement_id = Column(UUID(as_uuid=True), ForeignKey("project_requirements.id", ondelete="CASCADE"), nullable=False)
    vendor_document_id = Column(UUID(as_uuid=True), ForeignKey("vendor_documents.id", ondelete="RESTRICT"), nullable=False) # ON DELETE RESTRICT
    created_at = Column(DateTime, default=datetime.utcnow)

    requirement = relationship("ProjectRequirement", back_populates="references")
    vendor_document = relationship("VendorDocument", back_populates="references")

class LlamaParseKey(Base):
    __tablename__ = "llamaparse_keys"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    api_key = Column(String(255), unique=True, nullable=False)
    status = Column(String(50), default="ACTIVE")
    rate_limit_reset_at = Column(DateTime, nullable=True)
    error_count = Column(Integer, default=0)
    last_used_at = Column(DateTime, nullable=True)

class SystemAuditLog(Base):
    __tablename__ = "system_audit_logs"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_type = Column(String(100), nullable=False)
    severity = Column(String(20), default="INFO")
    message = Column(TEXT, nullable=False)
    details = Column(JSONB, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
