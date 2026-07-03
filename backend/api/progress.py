from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.database.config import get_db
from backend.database.models import Project
from pydantic import BaseModel
from typing import Dict, Set
import asyncio
import uuid

router = APIRouter()

class ProgressResponse(BaseModel):
    id: str
    name: str
    status: str
    total_rows: int
    processed_rows: int
    progress_percentage: float

@router.get("/api/projects/{project_id}/progress", response_model=ProgressResponse)
async def get_project_progress(project_id: str, db: AsyncSession = Depends(get_db)):
    """HTTP Endpoint trả về thông số tiến trình hiện tại của dự án (phục vụ HTTP Polling)."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")
        
    result = await db.execute(select(Project).filter(Project.id == proj_uuid))
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    progress_percentage = 0.0
    if project.total_rows > 0:
        progress_percentage = round((project.processed_rows / project.total_rows) * 100, 2)

    return ProgressResponse(
        id=str(project.id),
        name=project.name,
        status=project.status,
        total_rows=project.total_rows,
        processed_rows=project.processed_rows,
        progress_percentage=progress_percentage
    )

class ConnectionManager:
    """Quản lý các kết nối WebSocket đang hoạt động."""
    
    def __init__(self):
        self.active_connections: Dict[str, Set[WebSocket]] = {}

    async def connect(self, project_id: str, websocket: WebSocket):
        await websocket.accept()
        if project_id not in self.active_connections:
            self.active_connections[project_id] = set()
        self.active_connections[project_id].add(websocket)

    def disconnect(self, project_id: str, websocket: WebSocket):
        if project_id in self.active_connections:
            self.active_connections[project_id].remove(websocket)
            if not self.active_connections[project_id]:
                del self.active_connections[project_id]

manager = ConnectionManager()

@router.websocket("/ws/projects/{project_id}")
async def websocket_endpoint(websocket: WebSocket, project_id: str, db: AsyncSession = Depends(get_db)):
    """WebSocket Endpoint đẩy liên tục cập nhật tiến độ (Reactive UI)."""
    await manager.connect(project_id, websocket)
    try:
        proj_uuid = uuid.UUID(project_id)
        
        while True:
            # Query sử dụng select để nạp trạng thái mới nhất từ Database
            result = await db.execute(select(Project).filter(Project.id == proj_uuid))
            project = result.scalars().first()
            
            if not project:
                await websocket.send_json({"error": "Project not found"})
                break

            progress_percentage = 0.0
            if project.total_rows > 0:
                progress_percentage = round((project.processed_rows / project.total_rows) * 100, 2)

            await websocket.send_json({
                "status": project.status,
                "total_rows": project.total_rows,
                "processed_rows": project.processed_rows,
                "progress_percentage": progress_percentage
            })
            
            # Kết thúc vòng lặp WebSocket nếu task xử lý đã hoàn thành (COMPLETED/FAILED)
            if project.status in ("COMPLETED", "FAILED"):
                break
                
            await asyncio.sleep(1)  # Đợi 1 giây trước khi truy vấn tiếp
            # Expire đối tượng cũ để buộc SQLAlchemy tải lại dữ liệu mới nhất ở vòng lặp sau
            db.expire(project)
            
    except WebSocketDisconnect:
        manager.disconnect(project_id, websocket)
    except Exception as e:
        try:
            await websocket.send_json({"error": str(e)})
        except Exception:
            pass
    finally:
        manager.disconnect(project_id, websocket)
