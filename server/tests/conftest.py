from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-secret-token"}


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        jarvis_api_token="test-secret-token",
        jarvis_db_path=tmp_path / "jarvis_test.db",
        openai_api_key="",
        scheduler_poll_seconds=60.0,
    )
    app = create_app(settings)
    with TestClient(app) as tc:
        yield tc
