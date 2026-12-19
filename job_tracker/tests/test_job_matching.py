from app.models import Job
from app.extensions import db


def test_match_jobs_ranks_and_explains_matches(client):
    db.session.add_all([
        Job(title="Python Data Analyst", company="Northstar", location="Remote",
            job_type="Full-time", tags="Python, SQL, analytics",
            description="Build reports and data pipelines"),
        Job(title="Graphic Designer", company="Studio", location="Bengaluru",
            job_type="Full-time", tags="Figma, Photoshop", description="Create visual assets"),
    ])
    db.session.commit()

    response = client.post("/api/jobs/match", json={"skills": "Python, SQL, communication"})
    assert response.status_code == 200
    data = response.get_json()
    assert data["total_matches"] >= 1
    first = data["items"][0]
    assert first["title"] == "Python Data Analyst"
    assert first["match_score"] == 67
    assert first["matched_skills"] == ["python", "sql"]
    assert first["missing_skills"] == ["communication"]


def test_match_jobs_requires_skills(client):
    response = client.post("/api/jobs/match", json={"skills": " , ; "})
    assert response.status_code == 400
    assert "at least one skill" in response.get_json()["error"]
