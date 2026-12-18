"""API security: permissions on every route, roles, CSRF, lockout, MFA, sessions, headers, limits."""
import time

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, Api, login
from zeroklip.security import totp

# Routes any signed-in user may call (reference data for pickers, own session, attachments check inside).
SIGNED_IN_ONLY = {
    "/meta", "/tax-codes", "/cost-centres", "/currencies", "/exchange-rates", "/exchange-rates/lookup",
    "/banking/accounts/options", "/attachments", "/attachments/{attachment_id}/download",
    "/attachments/{attachment_id}",
}
PUBLIC = {"/auth/login"}


def iter_routes(routes, prefix=""):
    for route in routes:
        if hasattr(route, "original_router"):  # FastAPI 0.16x nests included routers
            context = getattr(route, "include_context", None)
            yield from iter_routes(route.original_router.routes, prefix + (getattr(context, "prefix", "") or ""))
        elif isinstance(route, APIRoute):
            yield prefix, route


def permissions_of(dependant):
    found = []
    for dependency in dependant.dependencies:
        if hasattr(dependency.call, "zeroklip_permission"):
            found.append(dependency.call.zeroklip_permission)
        found += permissions_of(dependency)
    return found


def test_every_route_declares_a_permission(app):
    missing, loose = [], []
    count = 0
    for _prefix, route in iter_routes(app.routes):
        if route.path.startswith("/{full_path"):
            continue
        count += 1
        path = route.path[len("/api/v1"):] if route.path.startswith("/api/v1") else route.path
        router_prefix = route.path  # routers carry their own prefix in path
        found = permissions_of(route.dependant)
        if any(path.endswith(p) for p in PUBLIC):
            continue
        if not found:
            missing.append(router_prefix)
        elif found == [None] and not any(path.endswith(p) for p in SIGNED_IN_ONLY):
            loose.append(router_prefix)
    assert count > 150
    assert not missing, f"routes without an auth dependency: {missing}"
    assert not loose, f"routes open to any signed-in user: {loose}"


def make_user(api, email, role, password="Temporary-Passw0rd-123"):
    response = api.post("/users", json={"email": email, "full_name": "Test Person", "role": role,
                                        "temporary_password": password})
    assert response.status_code == 201, response.text
    return response.json()


def first_login(client, email, password="Temporary-Passw0rd-123", new="Brand-New-Passw0rd-456"):
    api = login(client, email, password)
    response = api.get("/customers")
    assert response.status_code == 403 and response.json()["detail"]["code"] == "password_change_required"
    response = api.post("/auth/change-password", json={"current_password": password, "new_password": new})
    assert response.status_code == 200, response.text
    return Api(client, response.json()["csrf_token"])


def test_unauthenticated_requests_are_refused(client):
    assert client.get("/api/v1/customers").status_code == 401
    assert client.get("/api/v1/dashboard").status_code == 401


def test_csrf_token_required_for_changes(api):
    response = api.client.post("/api/v1/customers", json={"name": "No Token"})
    assert response.status_code == 403
    response = api.client.post("/api/v1/customers", json={"name": "Bad Token"}, headers={"X-CSRF-Token": "x" * 32})
    assert response.status_code == 403
    assert api.post("/customers", json={"name": "Good Token"}).status_code == 201


def test_roles_are_enforced(app, api):
    make_user(api, "viewer@company.test", "viewer")
    make_user(api, "books@company.test", "bookkeeper")
    make_user(api, "pay@company.test", "payroll")
    with TestClient(app) as c1:
        viewer = first_login(c1, "viewer@company.test")
        assert viewer.get("/reports/trial-balance").status_code == 200
        assert viewer.post("/customers", json={"name": "Nope Ltd"}).status_code == 403
        assert viewer.get("/payroll/employees").status_code == 403
        assert viewer.get("/audit").status_code == 403
    with TestClient(app) as c2:
        books = first_login(c2, "books@company.test")
        assert books.post("/customers", json={"name": "Allowed Ltd"}).status_code == 201
        codes = {a["code"]: a["id"] for a in books.get("/accounts").json()}
        journal = books.post("/journals", json={"journal_date": "2026-06-10", "description": "Accrual", "lines": [
            {"account_id": codes["6000"], "debit": "10.00"}, {"account_id": codes["2050"], "credit": "10.00"}]})
        assert journal.status_code == 201, journal.text
        assert books.post(f"/journals/{journal.json()['id']}/post").status_code == 403
        assert books.get("/users").status_code == 403
        assert books.put("/company", json={"require_mfa": True}).status_code == 403
    with TestClient(app) as c3:
        payroll = first_login(c3, "pay@company.test")
        assert payroll.get("/payroll/employees").status_code == 200
        assert payroll.get("/sales/documents").status_code == 403
        assert payroll.get("/dashboard").json().get("limited") is True


def test_users_cannot_promote_themselves(api):
    me = api.get("/auth/me").json()
    response = api.patch(f"/users/{me['id']}", json={"role": "viewer"})
    assert response.status_code == 403


def test_account_lockout_after_failed_sign_ins(client):
    for _ in range(5):
        response = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-123"})
        assert response.status_code == 401
    response = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert response.status_code == 401  # locked, same generic message
    assert "temporarily locked" in response.json()["detail"]


def test_unknown_and_wrong_password_give_the_same_answer(client):
    a = client.post("/api/v1/auth/login", json={"email": "nobody@nowhere.test", "password": "x" * 12})
    b = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": "x" * 12})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_login_rate_limit(app, env):
    from zeroklip.api.routes import auth as auth_routes
    from zeroklip.security.ratelimit import SlidingWindowLimiter

    auth_routes._limiter = SlidingWindowLimiter(3, 60)
    with TestClient(app) as c:
        codes = [c.post("/api/v1/auth/login", json={"email": f"x{i}@y.test", "password": "z" * 12}).status_code
                 for i in range(4)]
    assert codes == [401, 401, 401, 429]


def test_mfa_flow_with_replay_protection(app, api):
    setup = api.post("/auth/mfa/setup").json()
    secret = setup["secret"]
    assert setup["uri"].startswith("otpauth://totp/")
    assert api.post("/auth/mfa/enable", json={"code": "000000"}).status_code in (400, 422)
    code = totp.current_code(secret)
    assert api.post("/auth/mfa/enable", json={"code": code}).json()["mfa_enabled"] is True
    with TestClient(app) as c:
        response = c.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        session = Api(c, response.json()["csrf_token"])
        assert response.json()["mfa_pending"] is True
        assert session.get("/customers").json()["detail"]["code"] == "mfa_required"
        # the code already used to enable MFA cannot be replayed
        assert session.post("/auth/mfa/verify", json={"code": code}).status_code == 401
        next_code = totp.current_code(secret, time.time() + 30)
        assert session.post("/auth/mfa/verify", json={"code": next_code}).status_code == 200
        assert session.get("/customers").status_code == 200


def test_password_change_signs_out_other_sessions(app, api):
    with TestClient(app) as other_client:
        other = login(other_client, ADMIN_EMAIL, ADMIN_PASSWORD)
        assert other.get("/auth/me").status_code == 200
        response = api.post("/auth/change-password", json={"current_password": ADMIN_PASSWORD,
                                                           "new_password": "Another-Strong-Passw0rd!"})
        assert response.status_code == 200
        assert other.get("/auth/me").status_code == 401


def test_weak_passwords_rejected(api):
    response = api.post("/users", json={"email": "weak@company.test", "full_name": "Weak Person", "role": "viewer",
                                        "temporary_password": "password"})
    assert response.status_code == 422


def test_logout_revokes_session(api):
    assert api.post("/auth/logout").status_code == 204
    assert api.get("/auth/me").status_code == 401


def test_security_headers(api):
    response = api.get("/auth/me")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert "server" not in response.headers
    cookie = api.client.cookies
    assert "zeroklip_session" in cookie


def test_api_docs_off_by_default(client):
    assert client.get("/api/docs").status_code in (404, 200)  # 200 = SPA fallback page, not Swagger
    assert "swagger" not in client.get("/api/docs").text.lower()
    assert client.get("/api/openapi.json").status_code == 404


def test_request_body_limit(api):
    big = "x" * (3 * 1024 * 1024)
    response = api.post("/customers", content=big, headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def test_spa_does_not_serve_files_outside_dist(client):
    for path in ("/../backend/zeroklip/config.py", "/..%2f..%2fbackend%2fdata%2fdata.key", "/%5c..%5cdata.key"):
        response = client.get(path)
        assert "ZEROKLIP_DATA_KEY" not in response.text and "BACKEND_DIR" not in response.text


@pytest.mark.parametrize("payload", ["'; DROP TABLE customers; --", "<script>alert(1)</script>"])
def test_hostile_text_is_stored_as_data(api, payload):
    response = api.post("/customers", json={"name": payload[:60]})
    assert response.status_code == 201
    listing = api.get("/customers", params={"q": payload[:20]})
    assert listing.status_code == 200
