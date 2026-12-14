def test_health_db_runs_a_query(client):
    response = client.get("/health/db")
    assert response.status_code == 200
    assert response.json() == {"database": "ok"}
