from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_reports_api_and_database_status():
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
