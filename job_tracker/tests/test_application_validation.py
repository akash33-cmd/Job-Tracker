def test_rejects_non_string_status_without_server_error(client, headers):
    response = client.post("/api/applications", headers=headers, json={
        "company": "Example", "role": "Analyst", "status": ["Offer"]
    })
    assert response.status_code == 400


def test_rejects_unsafe_application_link(client, headers):
    response = client.post("/api/applications", headers=headers, json={
        "company": "Example", "role": "Analyst", "link": "javascript:alert(1)"
    })
    assert response.status_code == 400


def test_accepts_https_application_link(client, headers):
    response = client.post("/api/applications", headers=headers, json={
        "company": "Example", "role": "Analyst", "link": "https://example.com/jobs/1"
    })
    assert response.status_code == 201
    assert response.get_json()["application"]["link"] == "https://example.com/jobs/1"
