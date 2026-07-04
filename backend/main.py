import os
import uvicorn
from dotenv import load_dotenv

# Tìm đường dẫn .env ở thư mục gốc và nạp cấu hình
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT_DIR, '.env'))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.api.progress import router as progress_router
from backend.api.projects import router as projects_router
from backend.api.vendors import router as vendors_router
from backend.api.settings import router as settings_router
from backend.api.customers import router as customers_router

app = FastAPI(
    title="RFP/RFI Assistant API",
    description="Backend API for managing bid proposals, document ingestion, and compliance reviews",
    version="1.0.0"
)

# Cấu hình CORS để frontend React SPA kết nối mượt mà
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Nhúng các router API
app.include_router(progress_router)
app.include_router(projects_router)
app.include_router(vendors_router)
app.include_router(settings_router)
app.include_router(customers_router)


@app.get("/health")
def health_check():
    return {"status": "healthy"}

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
