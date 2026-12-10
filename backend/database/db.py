from dotenv import load_dotenv
from psycopg_pool import ConnectionPool
from pathlib import Path
import os

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

pool = ConnectionPool(
    conninfo=(
        f"host={os.getenv('DB_HOST')} "
        f"dbname={os.getenv('DB_NAME')} "
        f"user={os.getenv('DB_USER')} "
        f"password={os.getenv('DB_PASSWORD')} "
        f"port={os.getenv('DB_PORT')} "
        "sslmode=require"
    ),
    min_size=1,
    max_size=5,
    max_lifetime=300,
    max_idle=60,
    check=ConnectionPool.check_connection
)
