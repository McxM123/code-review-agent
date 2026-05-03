import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from web.api import app
    return TestClient(app)


class TestHealthEndpoint:
    def test_health_returns_200(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["version"] == "2.0.0"


class TestRootEndpoint:
    def test_root_returns_html_or_json(self, client):
        response = client.get("/")
        assert response.status_code == 200


class TestSecurityHeaders:
    def test_response_has_security_headers(self, client):
        response = client.get("/health")
        assert "X-Content-Type-Options" in response.headers
        assert "X-Frame-Options" in response.headers
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"

    def test_rate_limit_headers_present(self, client):
        response = client.get("/health")
        assert "X-RateLimit-Limit" in response.headers
        assert "X-RateLimit-Remaining" in response.headers


class TestAuthEndpoints:
    def test_register_user(self, client):
        response = client.post("/api/auth/register", json={
            "username": "testuser",
            "email": "test@example.com",
            "role": "viewer",
        })
        assert response.status_code == 200
        data = response.json()
        assert "user_id" in data
        assert "api_key" in data
        assert data["username"] == "testuser"
        assert data["role"] == "viewer"

    def test_register_duplicate_username(self, client):
        client.post("/api/auth/register", json={
            "username": "dupuser",
            "email": "dup@example.com",
        })
        response = client.post("/api/auth/register", json={
            "username": "dupuser",
            "email": "dup2@example.com",
        })
        assert response.status_code == 409

    def test_login_with_api_key(self, client):
        reg = client.post("/api/auth/register", json={
            "username": "loginuser",
            "email": "login@example.com",
        })
        api_key = reg.json()["api_key"]

        response = client.post("/api/auth/login", json={
            "username": "loginuser",
            "api_key": api_key,
        })
        assert response.status_code == 200
        data = response.json()
        assert "token" in data
        assert data["token_type"] == "bearer"

    def test_login_invalid_credentials(self, client):
        response = client.post("/api/auth/login", json={
            "username": "nonexistent_user_xyz",
        })
        assert response.status_code == 401


class TestReviewEndpoint:
    def test_create_review_basic(self, client):
        response = client.post("/api/review", json={
            "code": "def hello():\n    print('hello')",
            "language": "python",
            "file_path": "test.py",
        })
        assert response.status_code == 200
        data = response.json()
        assert "task_id" in data
        assert data["status"] == "completed"
        assert "findings" in data
        assert "summary" in data

    def test_review_validates_empty_code(self, client):
        response = client.post("/api/review", json={
            "code": "",
        })
        assert response.status_code == 400

    def test_review_rejects_invalid_language(self, client):
        response = client.post("/api/review", json={
            "code": "some code",
            "language": "invalid_lang",
        })
        assert response.status_code == 400


class TestScanEndpoint:
    def test_scan_detects_issues(self, client):
        response = client.post("/api/scan", json={
            "code": "password = 'secret123'\nos.system(cmd)\nquery = 'SELECT * FROM users WHERE id=' + uid",
            "language": "python",
        })
        assert response.status_code == 200
        data = response.json()
        assert data["total_matches"] > 0

    def test_scan_clean_code(self, client):
        response = client.post("/api/scan", json={
            "code": "def greet(name):\n    return f'Hello {name}'",
            "language": "python",
        })
        assert response.status_code == 200
        data = response.json()
        security_matches = [m for m in data["matches"] if m["category"] == "security"]
        assert len(security_matches) == 0


class TestDiffEndpoint:
    def test_analyze_diff(self, client):
        diff = """diff --git a/test.py b/test.py
--- a/test.py
+++ b/test.py
@@ -1,3 +1,5 @@
 def hello():
     print("hello")
+    x = 1
+    y = 2
+    return x + y
"""
        response = client.post("/api/diff/analyze", json={"diff_text": diff})
        assert response.status_code == 200
        data = response.json()
        assert data["files_changed"] >= 1
        assert data["total_additions"] > 0

    def test_analyze_empty_diff(self, client):
        response = client.post("/api/diff/analyze", json={"diff_text": ""})
        assert response.status_code == 400


class TestRulesEndpoint:
    def test_list_rules(self, client):
        response = client.get("/api/rules")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] > 0

    def test_list_rules_by_category(self, client):
        response = client.get("/api/rules?category=security")
        assert response.status_code == 200
        data = response.json()
        assert all(r["category"] == "security" for r in data["rules"])

    def test_rule_stats(self, client):
        response = client.get("/api/rules/stats")
        assert response.status_code == 200
        data = response.json()
        assert "total_rules" in data
        assert "by_category" in data


class TestReviewsEndpoint:
    def test_list_reviews(self, client):
        response = client.get("/api/reviews")
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_get_nonexistent_review(self, client):
        response = client.get("/api/reviews/99999")
        assert response.status_code == 404


class TestStatsEndpoint:
    def test_get_stats(self, client):
        response = client.get("/api/stats")
        assert response.status_code == 200
        data = response.json()
        assert "total_reviews" in data
        assert "total_findings" in data
        assert "findings_by_severity" in data


class TestAgentStatusEndpoint:
    def test_agent_status(self, client):
        response = client.get("/api/agents/status")
        assert response.status_code == 200


class TestFixEndpoints:
    def test_list_fix_workflows(self, client):
        response = client.get("/api/fix/workflows")
        assert response.status_code == 200

    def test_get_nonexistent_workflow(self, client):
        response = client.get("/api/fix/workflows/nonexistent-id")
        assert response.status_code == 404


class TestRateLimiting:
    def test_rate_limit_returns_429(self, client):
        from web.api import rate_limiter
        rate_limiter._requests.clear()

        for _ in range(60):
            client.get("/health")

        response = client.get("/health")
        assert response.status_code == 429
        data = response.json()
        assert data["error_code"] == "RATE_LIMIT_EXCEEDED"

        rate_limiter._requests.clear()


class TestErrorHandling:
    def test_custom_error_format(self, client):
        response = client.post("/api/auth/login", json={
            "username": "ghost_user_xyz_12345",
        })
        assert response.status_code == 401
        data = response.json()
        assert "error_code" in data
        assert "message" in data
