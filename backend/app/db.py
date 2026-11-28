"""SQLite connection. The database is a single file in the repo root."""
from pathlib import Path

from sqlmodel import SQLModel, create_engine

from backend.app import models  # noqa: F401  (registers the tables)

REPO_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = REPO_ROOT / "spectrace.db"


def get_engine(db_path: Path = DB_PATH):
    return create_engine(f"sqlite:///{db_path}")


def reset_database(db_path: Path = DB_PATH):
    """Delete and recreate the database so every pipeline run starts clean."""
    if db_path.exists():
        db_path.unlink()
    engine = get_engine(db_path)
    SQLModel.metadata.create_all(engine)
    return engine
