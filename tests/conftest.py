"""Pytest fixtures providing an isolated SQLite database and FastAPI TestClient."""

import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("APP_ENV", "testing")
os.environ.setdefault("RATE_LIMIT_REQUESTS", "1000")
os.environ.setdefault("DOWNLOAD_DIR", str(Path(tempfile.gettempdir()) / "mediaflow_test_downloads"))
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(tempfile.gettempdir()) / 'mediaflow_pytest.db').as_posix()}"

from backend.database import Base, SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services.job_manager import seed_initial_data  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_initial_data(db)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c
