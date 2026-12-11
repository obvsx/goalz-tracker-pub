import os

# TestClient sends "Host: testserver"; production does not allow that name.
os.environ.setdefault("GOALZ_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import Base, get_session
import app.models  # noqa: F401  (register tables before app import)
from app.main import app


@pytest.fixture(scope="session")
def db_engine():
    return create_engine(settings.test_database_url, future=True)


@pytest.fixture
def db(db_engine):
    # Drop/recreate per test for clean isolation. The API commits, so a
    # transaction-rollback fixture would leak state between tests; a fresh
    # schema each test is simpler and correct for this small suite.
    Base.metadata.drop_all(db_engine)
    Base.metadata.create_all(db_engine)
    Session = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_session] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()
