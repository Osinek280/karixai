def test_health_and_status(api, conn):
    assert api.get("/api/health").json() == {"ok": True}
    assert api.get("/api/status").json() == {"worker": False, "failed": []}
    conn.execute("INSERT INTO worker(seen) VALUES (now())")
    assert api.get("/api/status").json()["worker"] is True


def test_other_websites_cannot_use_the_panel(api):
    assert api.get("/api/status", headers={"host": "evil.example"}).status_code == 403
    assert api.get("/api/status", headers={"origin": "https://evil.example"}).status_code == 403
    assert api.get("/api/status", headers={"origin": "http://localhost:8100"}).status_code == 200
