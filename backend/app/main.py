"""FastAPI entry point. Run from the repo root:
    uvicorn backend.app.main:app --reload
then open http://127.0.0.1:8000/docs
"""
from fastapi import FastAPI
from sqlmodel import Session, select

from backend.app.db import get_engine
from backend.app.models import GapRecord

app = FastAPI(title="SpecTrace")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/gaps")
def gaps():
    """Gap records from the last pipeline run."""
    with Session(get_engine()) as session:
        return session.exec(select(GapRecord)).all()
