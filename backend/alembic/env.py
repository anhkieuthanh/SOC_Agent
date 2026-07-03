import os
import sys
from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context
from dotenv import load_dotenv

# Nạp cấu hình .env từ thư mục gốc của dự án
root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(root_dir, '.env'))

# Nạp Alembic Config object
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Khai báo metadata của models sử dụng import thống nhất tiền tố backend
from backend.database.config import Base
import backend.database.models  # Nạp toàn bộ model để Alembic phát hiện cấu trúc bảng

target_metadata = Base.metadata

# Danh sách các bảng thuộc sở hữu của Backend
BACKEND_TABLES = {
    "projects",
    "project_requirements",
    "requirement_history",
    "vendor_documents",
    "requirement_references",
    "llamaparse_keys",
    "system_audit_logs"
}

def include_object(object, name, type_, reflected, compare_to):
    if type_ == "table":
        # Nếu bảng nằm trong Database thực tế (reflected=True)
        # nhưng không thuộc danh sách quản lý của Backend, ta bỏ qua hoàn toàn.
        if reflected and name not in BACKEND_TABLES:
            return False
    return True

def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = os.getenv("DATABASE_URL")
    if not url:
        url = config.get_main_option("sqlalchemy.url")
        
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table="alembic_version_backend",
        include_object=include_object
    )

    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    db_url = os.getenv("DATABASE_URL")
    
    alembic_config = config.get_section(config.config_ini_section, {})
    if db_url:
        alembic_config["sqlalchemy.url"] = db_url

    connectable = engine_from_config(
        alembic_config,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, 
            target_metadata=target_metadata,
            version_table="alembic_version_backend",
            include_object=include_object
        )

        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
