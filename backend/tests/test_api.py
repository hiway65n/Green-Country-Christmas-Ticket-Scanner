"""Integration tests for FastAPI REST endpoints."""

from fastapi.testclient import TestClient

from app.main import create_app


def _make_client(tmp_path):
    db_file = tmp_path / "test_tickets.db"
    app = create_app(db_path=str(db_file))
    return TestClient(app)


def test_health_and_stations(tmp_path):
    with _make_client(tmp_path) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["tickets_count"] == 0

        st = client.get("/api/stations")
        assert st.status_code == 200
        ids = [s["id"] for s in st.json()["stations"]]
        assert ids == ["KWON", "KYFM", "KRIG", "KPGM"]


def test_ticket_crud_bulk_range_lookup_and_csv(tmp_path):
    with _make_client(tmp_path) as client:
        # Add single
        r = client.post("/api/tickets", json={"number": "0-32-80-46", "store": "Hideaway", "note": "Lunch"})
        assert r.status_code == 200
        assert r.json()["created"] is True
        tid = r.json()["item"]["id"]
        assert r.json()["item"]["formatted"] == "0-32-80-46"

        # Duplicate add returns created=False
        dup = client.post("/api/tickets", json={"number": "0328046"})
        assert dup.status_code == 200
        assert dup.json()["created"] is False

        # Invalid add returns 400
        bad = client.post("/api/tickets", json={"number": "12345"})
        assert bad.status_code == 400

        # Bulk add
        bulk = client.post(
            "/api/tickets/bulk",
            json={"raw_text": "0-32-80-46\n0-64-20-01\n999", "default_store": "Tractor Supply"},
        )
        assert bulk.status_code == 200
        assert bulk.json()["added_count"] == 1
        assert bulk.json()["duplicate_count"] == 1
        assert bulk.json()["invalid_count"] == 1

        # Range add
        rng = client.post(
            "/api/tickets/range",
            json={"start_number": "0-11-33-60", "end_number": "0-11-33-62", "store": "Fast Track"},
        )
        assert rng.status_code == 200
        assert rng.json()["added_count"] == 3

        # Lookup exact + close
        lk = client.get("/api/tickets/lookup?q=0-32-80-46")
        assert lk.status_code == 200
        assert len(lk.json()["exact_owned"]) == 1

        lk_close = client.get("/api/tickets/lookup?q=0-32-80-47")
        assert lk_close.status_code == 200
        assert len(lk_close.json()["close_owned"]) == 1

        # Update
        up = client.patch(f"/api/tickets/{tid}", json={"note": "Updated note"})
        assert up.status_code == 200
        assert up.json()["item"]["note"] == "Updated note"

        # CSV export
        csv_resp = client.get("/api/tickets/export.csv")
        assert csv_resp.status_code == 200
        assert "0-32-80-46" in csv_resp.text

        # Delete
        dl = client.delete(f"/api/tickets/{tid}")
        assert dl.status_code == 200
        assert dl.json()["deleted"] is True


def test_simulate_listen_and_settings(tmp_path):
    with _make_client(tmp_path) as client:
        client.post("/api/tickets", json={"number": "0-32-80-46", "store": "Action Comm"})

        # Exact match simulation
        sim = client.post("/api/listen/simulate", json={"text": "zero thirty-two eighty forty-six"})
        assert sim.status_code == 200
        data = sim.json()
        assert len(data["detected"]) == 1
        assert data["detected"][0]["match_type"] == "exact"
        assert data["detected"][0]["alert"] is True

        # Close match simulation (1 digit off)
        sim_close = client.post("/api/listen/simulate", json={"number": "0-32-80-49"})
        assert sim_close.status_code == 200
        assert sim_close.json()["detected"][0]["match_type"] == "close"
        assert sim_close.json()["detected"][0]["alert"] is True

        # History
        hist = client.get("/api/listen/history")
        assert hist.status_code == 200
        assert len(hist.json()["events"]) == 2

        # Settings update disables close match alerts
        s = client.put("/api/settings", json={"close_match_alerts": False, "auto_scrape_minutes": 15})
        assert s.status_code == 200
        assert s.json()["close_match_alerts"] is False
        assert s.json()["auto_scrape_minutes"] == 15

        sim_close2 = client.post("/api/listen/simulate", json={"number": "0-32-80-48"})
        assert sim_close2.status_code == 200
        assert sim_close2.json()["detected"][0]["match_type"] == "close"
        assert sim_close2.json()["detected"][0]["alert"] is False
