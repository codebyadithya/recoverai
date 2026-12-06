from datetime import datetime, timedelta

from sqlalchemy import text


def test_health_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["service"] == "recoverai-api"
    assert body["database"] == "ok"
    assert body["timestamp_utc"].endswith("Z")
    ts = datetime.fromisoformat(body["timestamp_utc"].replace("Z", "+00:00"))
    assert abs(datetime.now(ts.tzinfo) - ts) < timedelta(seconds=30)
    assert set(body) == {"status", "service", "database", "timestamp_utc"}


def test_health_reports_database_failure(client):
    client.app.state.engine.dispose()
    # Break connectivity by dropping the table-less connection: point factory at a bad engine.
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    bad = create_engine("sqlite:////nonexistent_dir_xyz/none.db")
    client.app.state.session_factory = sessionmaker(bind=bad)
    r = client.get("/api/health")
    assert r.status_code == 503
    assert r.json()["database"] == "unavailable"
    assert "nonexistent" not in r.text


def test_docs_available(client):
    assert client.get("/docs").status_code == 200


def test_cors_allows_dev_origin_only(client):
    ok = client.options(
        "/api/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options(
        "/api/health",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in bad.headers


def test_foreign_keys_pragma_enabled(db):
    assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
