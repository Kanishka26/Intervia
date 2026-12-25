import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import auth

client = TestClient(app)

@pytest.fixture(autouse=True)
def mock_employer_auth(monkeypatch):
    monkeypatch.setattr(auth, "current_uid", lambda auth_hdr=None, role=None: "test-recruiter")
    monkeypatch.setattr(
        auth,
        "current_user",
        lambda auth_hdr=None, role=None: {
            "uid": "test-recruiter",
            "role": "employer",
            "company_name": "Acme Corp",
        },
    )

def test_candidate_density_endpoint_bengaluru():
    res = client.get("/api/employer/candidate-density?domain=fullstack&city=Bengaluru&radius_km=35")
    assert res.status_code == 200
    data = res.json()
    assert data["city"]["name"] == "Bengaluru"
    assert data["domain"]["id"] == "fullstack"
    assert data["density_metrics"]["total_in_radius"] > 0
    assert len(data["sub_hubs"]) >= 4
    assert len(data["feeder_institutions"]) >= 3
    assert len(data["heatmap_points"]) > 10

def test_candidate_density_endpoint_aiml_hyderabad():
    res = client.get("/api/employer/candidate-density?domain=aiml&city=Hyderabad&level=senior&radius_km=35")
    assert res.status_code == 200
    data = res.json()
    assert data["city"]["name"] == "Hyderabad"
    assert data["domain"]["id"] == "aiml"
    assert data["density_metrics"]["experience_filter"] == "senior"
    assert len(data["sub_hubs"]) >= 3

def test_employer_list_jobs():
    res = client.get("/api/employer/jobs")
    assert res.status_code == 200
    data = res.json()
    assert "jobs" in data
    assert isinstance(data["jobs"], list)


def test_candidate_density_skill_filter():
    # Unfiltered baseline count
    base = client.get("/api/employer/candidate-density?domain=fullstack&city=Bengaluru&radius_km=35").json()
    # Filter for specific skill present on subset of hubs/candidates
    filtered = client.get("/api/employer/candidate-density?domain=fullstack&city=Bengaluru&radius_km=35&skills=Docker").json()
    assert "available_skills" in filtered
    assert filtered["active_skills"] == ["docker"] or [s.lower() for s in filtered["active_skills"]] == ["docker"]
    assert len(filtered["sub_hubs"]) <= len(base["sub_hubs"])
    assert filtered["density_metrics"]["total_in_radius"] <= base["density_metrics"]["total_in_radius"]
    for hub in filtered["sub_hubs"]:
        assert any("docker" in s.lower() for s in hub["top_skills"])
    for cand in filtered["sample_candidates"]:
        assert any("docker" in s.lower() for s in cand["skills"])

    # Filter for non-existent skill returns empty clusters and candidates cleanly
    empty = client.get("/api/employer/candidate-density?domain=fullstack&city=Bengaluru&skills=COBOL99").json()
    assert empty["sub_hubs"] == []
    assert empty["heatmap_points"] == []
    assert empty["sample_candidates"] == []
    assert empty["density_metrics"]["total_in_radius"] == 0
