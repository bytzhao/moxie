"""
To Test:
- the web pages are served, and don't shadow the API routes
"""

import pytest
from fastapi.testclient import TestClient

from backend.main import moxie


@pytest.mark.parametrize("path", ["/", "/decode.html", "/results.html", "/app.js"])
def test_pages_are_served(path):
    assert TestClient(moxie).get(path).status_code == 200


def test_api_still_reachable():
    assert TestClient(moxie).get("/api/health").json() == {"status": "OK"}
