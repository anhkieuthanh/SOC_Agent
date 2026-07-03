from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from backend.database.models import SystemAuditLog

async def log_audit_event_async(
    db: AsyncSession,
    event_type: str,
    severity: str,
    message: str,
    details: dict = None
) -> None:
    """Ghi nhận sự kiện kiểm toán hệ thống bất đồng bộ."""
    log = SystemAuditLog(
        event_type=event_type,
        severity=severity,
        message=message,
        details=details
    )
    db.add(log)
    await db.commit()

def log_audit_event_sync(
    db: Session,
    event_type: str,
    severity: str,
    message: str,
    details: dict = None
) -> None:
    """Ghi nhận sự kiện kiểm toán hệ thống đồng bộ."""
    log = SystemAuditLog(
        event_type=event_type,
        severity=severity,
        message=message,
        details=details
    )
    db.add(log)
    db.commit()
