"""班级云盘：权限、配额、运行维护开关、同步失效与账号标识。

外部 Quantum 用本机 HTTP 服务代替，OA 后端、数据库和客户端请求都走真实进程。
这样能验证同步请求实际带出的身份、空间权限和配额，又不要求 CI 启动 Docker。
"""

import base64
import json
import stat
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import yaml


PW = "initpass123"
ADMIN = "2024000001"
CM = "2024000002"
STUDENT = "2024000003"
TAILS = {ADMIN: "010001", CM: "010002", STUDENT: "010003"}
DAV_MASTER_PW = "dav-master-pass-123"
DAV_ALLOWED_IP = "203.0.113.9"
DAV_BLOCKED_IP = "198.51.100.9"


class FakeQuantum:
    """记录后端实际同步到 Quantum 的账号、分组和空间配额。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.fail = False
        self.generations = 0
        self.created = {}
        self.groups = {}
        self.quotas = {}
        self.group_definitions = set()
        self.secrets = set()
        self.remote_users = []
        self.mutations = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _json(self, status, value):
                raw = json.dumps(value, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                if raw:
                    self.wfile.write(raw)

            def _body(self):
                size = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(size) if size else b""

            def _handle(self):
                path = urlsplit(self.path).path
                query = parse_qs(urlsplit(self.path).query)
                body = self._body()
                with owner.lock:
                    if self.headers.get("X-OA-Archive-Sync"):
                        owner.secrets.add(self.headers["X-OA-Archive-Sync"])
                    if owner.fail:
                        return self._json(502, {"detail": "temporary failure"})
                    if path == "/space/_sync/api/users" and self.command == "GET":
                        owner.generations += 1
                        owner.created = {}
                        return self._json(200, list(owner.remote_users))
                    if path == "/space/_sync/api/users" and self.command == "POST":
                        data = json.loads(body)["data"]
                        owner.created[data["username"]] = data
                        return self._json(201, {"username": data["username"]})
                    if path == "/space/_sync/api/users" and self.command == "DELETE":
                        username = query.get("username", [""])[0]
                        owner.mutations.append(("delete_account", username))
                        owner.remote_users = [
                            user for user in owner.remote_users
                            if user.get("username") != username
                        ]
                        return self._json(200, {})
                    if path == "/space/_sync/api/access/user-groups":
                        data = json.loads(body)
                        missing = set(data["groups"]) - owner.group_definitions
                        if missing:
                            return self._json(400, {
                                "message": "unknown groups: " + ", ".join(sorted(missing)),
                            })
                        owner.groups[data["user"]] = data["groups"]
                        return self._json(200, {})
                    if path == "/space/_sync/api/access/group":
                        data = json.loads(body)
                        group = data["group"]
                        if group in owner.group_definitions:
                            return self._json(409, {"message": "group already exists"})
                        owner.group_definitions.add(group)
                        return self._json(200, {"message": "group saved"})
                    if path == "/space/_sync/api/quotas" and self.command == "GET":
                        return self._json(200, [])
                    if path == "/space/_sync/api/quotas" and self.command == "POST":
                        data = json.loads(body)
                        owner.quotas[data["source"]] = data
                        return self._json(201, {})
                    if path == "/space/_user/api/resources" and self.command == "DELETE":
                        owner.mutations.append(("destroy_space", query.get("path", [""])[0]))
                        return self._json(200, {})
                    if path in (
                        "/space/_bootstrap/api/resources",
                        "/space/_sync/api/resources",
                        "/space/_user/api/resources",
                    ):
                        self.send_response(409)
                        self.end_headers()
                        return
                    if path == "/space/_bootstrap/api/users":
                        return self._json(200, {
                            "username": self.headers.get("X-OA-Archive-User", ""),
                            "scopes": [],
                        })
                    if path == "/space/api/users" and self.command == "GET":
                        return self._json(200, {
                            "username": query.get("username", [""])[0],
                            "scopes": [],
                        })
                    if path == "/space/api/users" and self.command == "PATCH":
                        self.send_response(204)
                        self.end_headers()
                        return
                    if self.command == "PUT":
                        return self._json(409, {})
                    return self._json(200, {})

            do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _handle

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.httpd.server_port}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)


def _client(b, no):
    client = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    response = client.post("/api/auth/login", json={"student_no": no, "password": TAILS[no]})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def drive(backend, tmp_path):
    quantum = FakeQuantum()
    secret = tmp_path / ".sync_secret"
    secret.write_text("unit-test-sync-secret\n", encoding="utf-8")
    secret.chmod(0o600)
    b = backend(
        db="space.db",
        BOOTSTRAP_PASSWORD=PW,
        OA_SPACE_GATEWAY=quantum.url,
        OA_SPACE_SYNC_SECRET_FILE=str(secret),
        OA_SPACE_SYNC_SECRET="",
        MASTER_PASSWORD=DAV_MASTER_PW,
        MASTER_PASSWORD_ALLOW_IPS="203.0.113.0/24",
    )
    assert b.login(password=PW).status_code == 200
    for no, name in [(ADMIN, "甲"), (CM, "乙"), (STUDENT, "丙")]:
        payload = {
            "student_no": no, "name": name,
            "id_card": f"11010120060101{TAILS[no]}",
        }
        if no == STUDENT:
            payload["political_status"] = "共青团员"
        response = b.client.post("/api/students", json=payload)
        assert response.status_code == 200, response.text
    response = b.client.post("/api/setup/finish", json={"admin_student_no": ADMIN})
    assert response.status_code == 200, response.text
    b.logout()
    assert b.login(ADMIN, TAILS[ADMIN]).status_code == 200
    response = b.client.put(f"/api/admin/users/{CM}/role", json={"role": "committee"})
    assert response.status_code == 200, response.text
    b.run("UPDATE users SET must_change_password = 0")
    cm = _client(b, CM)
    student = _client(b, STUDENT)
    try:
        yield SimpleNamespace(
            b=b, quantum=quantum, secret=secret, cm=cm, student=student,
        )
    finally:
        cm.close()
        student.close()
        quantum.close()


def _limits(client):
    response = client.get("/api/space/limits")
    assert response.status_code == 200, response.text
    return response.json()


def test_permissions_quotas_and_runtime_switch(drive):
    assert drive.b.client.get("/api/auth/me").json()["archive_enabled"] is True
    limits = _limits(drive.b.client)
    assert limits == {
        "enabled": True,
        "personal_student_mb": 200,
        "personal_committee_mb": 1024,
        "public_gb": 10.0,
        "work_gb": 10.0,
        "league_gb": 10.0,
        "management_gb": 10.0,
        "announcement_gb": 10.0,
    }

    admin_identity = drive.b.client.get("/api/space/identity")
    cm_identity = drive.cm.get("/api/space/identity")
    student_identity = drive.student.get("/api/space/identity")
    assert [r.status_code for r in (admin_identity, cm_identity, student_identity)] == [204, 204, 204]
    assert "archive-admin" in admin_identity.headers["x-archive-groups"]
    assert "oa-committee" in cm_identity.headers["x-archive-groups"]
    assert "oa-committee" not in student_identity.headers["x-archive-groups"]
    assert "students-only" in student_identity.headers["x-archive-groups"]
    assert "oa-league" in student_identity.headers["x-archive-groups"]
    assert "oa-league" not in cm_identity.headers["x-archive-groups"]

    with drive.quantum.lock:
        created = drive.quantum.created
        assert drive.quantum.secrets == {"unit-test-sync-secret"}
        assert {s["name"] for s in created[CM]["scopes"]} == {
            "个人空间", "公共空间", "工作空间", "公告空间",
        }
        assert "管理空间" not in {s["name"] for s in created[CM]["scopes"]}
        admin_scopes = {s["name"]: s for s in created[ADMIN]["scopes"]}
        assert set(admin_scopes) == {
            "个人空间", "公共空间", "工作空间", "支部空间", "管理空间", "公告空间",
        }
        assert admin_scopes["个人空间"]["scope"] == f"/{ADMIN}"
        assert all(admin_scopes[name]["permissions"]["create"] is True for name in (
            "公共空间", "工作空间", "支部空间", "管理空间", "公告空间",
        ))
        scopes = {s["name"]: s for s in created[STUDENT]["scopes"]}
        assert "支部空间" in scopes and "工作空间" not in scopes
        assert scopes["个人空间"]["quota"]["limitBytes"] == 200 * 1024 * 1024
        assert scopes["公告空间"]["permissions"]["create"] is False
        assert drive.quantum.quotas["公共空间"]["limitBytes"] == 10 * 1024**3
        assert drive.quantum.quotas["支部空间"]["limitBytes"] == 10 * 1024**3
        generations = drive.quantum.generations

    assert drive.quantum.group_definitions == {
        "oa-member", "oa-class", "oa-committee", "students-only",
        "oa-league", "archive-admin",
    }

    disabled = drive.b.client.put("/api/space/limits", json={**limits, "enabled": False})
    assert disabled.status_code == 200, disabled.text
    assert drive.student.get("/api/auth/me").json()["archive_enabled"] is False
    assert drive.student.get("/api/space/identity").status_code == 403
    assert drive.b.client.post("/api/space/prepare").status_code == 403
    assert drive.quantum.generations == generations, "关闭功能不能清账号或重写授权"
    assert drive.cm.get("/api/space/limits").status_code == 403
    assert drive.cm.put("/api/space/limits", json=limits).status_code == 403

    enabled = drive.b.client.put("/api/space/limits", json={
        **limits,
        "enabled": True,
        "personal_student_mb": 256,
        "public_gb": 12,
    })
    assert enabled.status_code == 200, enabled.text
    assert drive.student.get("/api/auth/me").json()["archive_enabled"] is True
    assert drive.student.get("/api/space/identity").status_code == 204
    with drive.quantum.lock:
        scopes = {s["name"]: s for s in drive.quantum.created[STUDENT]["scopes"]}
        assert scopes["个人空间"]["quota"]["limitBytes"] == 256 * 1024 * 1024
        assert drive.quantum.quotas["公共空间"]["limitBytes"] == 12 * 1024**3


def test_sync_failure_suspends_drive_until_successful_recovery(drive):
    drive.quantum.fail = True
    changed = drive.b.client.put(f"/api/admin/users/{CM}/role", json={"role": "student"})
    assert changed.status_code == 200, changed.text
    # OA 本身继续可用，但可能过期的云盘权限全部停止放行。
    assert drive.b.client.get("/api/admin/users").status_code == 200
    assert drive.b.client.get("/api/space/identity").status_code == 403
    retry = drive.b.client.post("/api/space/prepare")
    assert retry.status_code == 503 and "同步失败" in retry.json()["detail"]

    drive.quantum.fail = False
    assert drive.b.client.post("/api/space/prepare").status_code == 200
    assert drive.student.get("/api/space/identity").status_code == 204
    with drive.quantum.lock:
        assert "oa-committee" not in drive.quantum.groups[CM]
        scopes = {s["name"] for s in drive.quantum.created[CM]["scopes"]}
        assert scopes == {"个人空间", "公共空间", "公告空间"}


@pytest.mark.parametrize("login_name,expected", [
    ("anonymous", "%61nonymous"),
    ("Anonymous", "%41nonymous"),
    ("ANONYMOUS", "%41NONYMOUS"),
    ("oa-anonymous", "%6Fa-anonymous"),
    ("OA-ANONYMOUS", "%4FA-ANONYMOUS"),
])
def test_reserved_external_names_have_distinct_quantum_identities(drive, login_name, expected):
    response = drive.b.client.post("/api/admin/external-users", data={
        "login_name": login_name,
        "display_name": f"测试账号 {login_name}",
        "password": "Pass1234",
        "role": "student",
    })
    assert response.status_code == 200, response.text
    client = httpx.Client(base_url=str(drive.b.client.base_url), timeout=10)
    login = client.post("/api/auth/login", json={"student_no": login_name, "password": "Pass1234"})
    assert login.status_code == 200, login.text
    try:
        identity = client.get("/api/space/identity")
        assert identity.status_code == 204, identity.text
        assert identity.headers["x-archive-user"] == expected
        assert identity.headers["x-archive-groups"] == "oa-member"
    finally:
        client.close()


def test_normal_account_identity_remains_unchanged(drive):
    identity = drive.student.get("/api/space/identity")
    assert identity.headers["x-archive-user"] == STUDENT


def test_league_membership_update_adds_and_removes_league_space(drive):
    student_id = drive.b.rows(
        "SELECT id FROM students WHERE student_no = ?", STUDENT,
    )[0][0]

    removed = drive.b.client.put(
        f"/api/students/{student_id}",
        data={"student_data": json.dumps({"political_status": "群众"})},
    )
    assert removed.status_code == 200, removed.text
    assert "支部空间" not in {
        s["name"] for s in drive.quantum.created[STUDENT]["scopes"]
    }
    assert "oa-league" not in drive.student.get(
        "/api/space/identity"
    ).headers["x-archive-groups"]

    added = drive.b.client.put(
        f"/api/students/{student_id}",
        data={"student_data": json.dumps({"political_status": "共青团员"})},
    )
    assert added.status_code == 200, added.text
    scopes = {s["name"]: s for s in drive.quantum.created[STUDENT]["scopes"]}
    assert scopes["支部空间"]["permissions"]["create"] is True
    assert "oa-league" in drive.student.get(
        "/api/space/identity"
    ).headers["x-archive-groups"]


def test_deleting_account_destroys_personal_space_before_quantum_account(drive):
    response = drive.b.client.post("/api/admin/external-users", data={
        "login_name": "temporary",
        "display_name": "临时账号",
        "password": "Pass1234",
        "role": "student",
    })
    assert response.status_code == 200, response.text
    with drive.quantum.lock:
        drive.quantum.remote_users = [{"username": "temporary", "scopes": []}]
        drive.quantum.mutations.clear()

    deleted = drive.b.client.delete("/api/admin/external-users/temporary")
    assert deleted.status_code == 200, deleted.text
    with drive.quantum.lock:
        assert drive.quantum.mutations == [
            ("destroy_space", "/temporary"),
            ("delete_account", "temporary"),
        ]
        assert drive.quantum.remote_users == []


def test_secret_script_generates_once_with_private_permissions(tmp_path):
    script = Path(__file__).resolve().parents[2] / "integrations/space/init-secret.sh"
    first_dir = tmp_path / "a"
    second_dir = tmp_path / "b"
    first = first_dir / ".sync_secret"
    second = second_dir / ".sync_secret"

    subprocess.run(["sh", str(script), str(first)], check=True)
    original = first.read_text(encoding="utf-8")
    subprocess.run(["sh", str(script), str(first)], check=True)
    subprocess.run(["sh", str(script), str(second)], check=True)

    assert len(original) >= 43
    assert first.read_text(encoding="utf-8") == original, "重启继续复用，不能每次换钥匙"
    assert second.read_text(encoding="utf-8") != original, "不同部署应生成不同密钥"
    assert stat.S_IMODE(first.stat().st_mode) == 0o600


def test_quantum_defaults_enable_clear_completed_queue():
    root = Path(__file__).resolve().parents[2]
    config = yaml.safe_load(
        (root / "integrations/space/quantum.yml").read_text(encoding="utf-8")
    )
    assert config["userDefaults"]["fileLoading"]["clearAll"] is True
    gateway = (
        root / "integrations/space/gateway.conf.template"
    ).read_text(encoding="utf-8")
    assert "auth/(?:token|signup|webauthn|logout)" in gateway
    assert "space/settings" in gateway
    assert "archive_blocked_api" in gateway
    assert r"GET:/space/api/users\?username=self$" in gateway
    assert "access|quotas" in gateway
    assert "archive_top_level_document" in gateway
    assert "upstream archive_quantum" in gateway and "keepalive 32;" in gateway
    assert "proxy_pass http://archive_quantum;" in gateway
    assert "upstream archive_oa" in gateway and "keepalive 16;" in gateway
    assert "server ${ARCHIVE_OA_HOST}:${ARCHIVE_OA_PORT} resolve;" in gateway
    assert "proxy_pass http://archive_oa/api/space/dav-identity;" in gateway
    assert gateway.index("proxy_pass http://archive_oa/api/space/dav-identity;") > gateway.index("upstream archive_oa")
    assert "ql_disable" in gateway
    assert 'if ($uri ~ "/\\._[^/]+$") { return 404; }' not in gateway
    assert "map \"$http_x_expected_entity_length:$content_length\" $archive_dav_file_total_size" in gateway
    assert "proxy_set_header X-File-Total-Size $archive_dav_file_total_size;" in gateway
    assert 'map $request_method $archive_dav_quota_available_match' in gateway
    assert 'map $request_method $archive_dav_quota_used_match' in gateway
    assert 'map $request_method $archive_dav_propfind_not_found_match' in gateway
    assert "sub_filter $archive_dav_quota_available_match" in gateway
    assert "sub_filter $archive_dav_quota_used_match" in gateway
    assert "sub_filter $archive_dav_propfind_not_found_match" in gateway
    assert "sub_filter_types application/xml text/xml;" in gateway
    assert 'sub_filter_once off;' in gateway
    assert "archive_dav_depth_blocked" in gateway
    assert r"~*^PROPFIND:(?:0|1)$ 0;" in gateway
    assert "if ($archive_dav_depth_blocked) { return 403; }" in gateway
    # Finder 需要 DAV Class 2 和 LOCK/UNLOCK 才按可写挂载；网关提供伪锁响应。
    assert 'OPTIONS "OPTIONS, PROPFIND, PROPPATCH, GET, HEAD, PUT, DELETE, MKCOL, COPY, MOVE, LOCK, UNLOCK"' in gateway
    assert 'add_header DAV "1, 2" always;' in gateway
    assert 'proxy_set_header If "";' in gateway
    assert "location = /_dav_lock {" in gateway
    assert "location = /_dav_proppatch {" in gateway
    assert "location = /_dav_unlock {" in gateway
    assert "default_type application/xml;" in gateway
    assert "Lock-Token" in gateway and "opaquelocktoken:" in gateway
    assert "$archive_dav_lockroot" in gateway
    assert "map $request_uri $archive_dav_lockroot" in gateway
    assert "error_page 418 = /_dav_lock;" in gateway
    assert "proxy_buffering on;" in gateway and "proxy_buffers 8 64k;" in gateway
    assert gateway.count("gzip_proxied any;") == 1
    assert gateway.index("gzip_proxied any;") > gateway.index("location ^~ /space/dav/")
    assert gateway.index("gzip_proxied any;") < gateway.index("location /space/_sync/")
    assert "gzip_types application/xml text/xml;" in gateway
    assert config["http"]["disableWebDAV"] is False
    assert config["http"]["baseURL"] == "/space"
    assert "/work-files" not in gateway
    assert "location ^~ /space/dav/" in gateway
    assert "dav-identity" in gateway
    assert "x_oa_dav_rate_limited" in gateway
    assert 'Authorization "Basic b2EtZGF2OnBsYWNlaG9sZGVy"' in gateway
    assert "client_max_body_size 0;" in gateway
    assert "archive_cross_origin_site" in gateway
    assert config["http"]["trustProxyHeaders"] is True
    assert config["http"]["trustedProxies"] == ["172.16.0.0/12"]
    assert "set_real_ip_from 172.16.0.0/12;" in gateway
    assert "real_ip_header X-Forwarded-For;" in gateway
    assert "real_ip_recursive on;" in gateway
    assert "proxy_set_header X-Real-IP $remote_addr;" in gateway
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in gateway

    main_compose = yaml.safe_load((root / "docker-compose.yml").read_text(encoding="utf-8"))
    gateway_env = main_compose["services"]["cloud-drive-gateway"]["environment"]
    assert gateway_env["ARCHIVE_QUANTUM_HOST"] == "cloud-drive"
    assert "cloud-drive" in main_compose["services"]

    standalone_compose = yaml.safe_load(
        (root / "integrations/space/compose.yml").read_text(encoding="utf-8")
    )
    gateway_env = standalone_compose["services"]["gateway"]["environment"]
    assert gateway_env["ARCHIVE_QUANTUM_HOST"] == "quantum"
    assert "quantum" in standalone_compose["services"]


# ---------- WebDAV ----------

def _dav_get(drive, username, password, *, ip=None, ua="Finder/1"):
    headers = {
        "Authorization": "Basic " + base64.b64encode(
            f"{username}:{password}".encode()
        ).decode(),
        "User-Agent": ua,
    }
    if ip:
        headers["X-Forwarded-For"] = ip
    return httpx.get(
        str(drive.b.client.base_url) + "/api/space/dav-identity",
        headers=headers, timeout=10,
    )


def _dav_bearer(drive, token, *, ip=None, ua="rclone/1"):
    headers = {
        "Authorization": f"Bearer {token}",
        "User-Agent": ua,
    }
    if ip:
        headers["X-Forwarded-For"] = ip
    return httpx.get(
        str(drive.b.client.base_url) + "/api/space/dav-identity",
        headers=headers, timeout=10,
    )


def _pat(client, password, *, scope=None):
    body = {"name": "WebDAV", "days": 30, "password": password}
    if scope:
        body["scope"] = scope
    r = client.post("/api/auth/tokens", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _dav_events(drive, no=STUDENT):
    return drive.b.rows(
        "SELECT event, ip FROM account_events WHERE student_no = ? AND event = 'dav_login' ORDER BY id",
        no,
    )


def test_dav_accepts_pat_with_account_actual_permissions(drive):
    pat = _pat(drive.b.client, TAILS[ADMIN])  # 默认 student scope
    assert pat["scope"] == "student"

    ok = _dav_get(drive, ADMIN, pat["token"])
    assert ok.status_code == 204, ok.text
    assert ok.headers["x-archive-user"] == ADMIN
    groups = ok.headers["x-archive-groups"].split(",")
    assert "archive-admin" in groups, "DAV 按账号真实权限，不按 PAT 的 student scope 降级"
    assert "oa-committee" in groups

    wrong_user = _dav_get(drive, STUDENT, pat["token"])
    assert wrong_user.status_code == 401
    assert "Basic" in wrong_user.headers.get("www-authenticate", "")

    missing = httpx.get(
        str(drive.b.client.base_url) + "/api/space/dav-identity", timeout=10,
    )
    assert missing.status_code == 401
    assert "Basic" in missing.headers.get("www-authenticate", "")

    # 吊销后的令牌立即失效
    revoke = drive.b.client.delete(f"/api/auth/tokens/{pat['id']}")
    assert revoke.status_code == 200, revoke.text
    assert _dav_get(drive, ADMIN, pat["token"]).status_code == 401

    # 过期令牌与未知令牌同样拒绝
    pat2 = _pat(drive.b.client, TAILS[ADMIN])
    drive.b.run("UPDATE access_tokens SET expires_at = '2000-01-01 00:00:00' WHERE id = ?", pat2["id"])
    assert _dav_get(drive, ADMIN, pat2["token"]).status_code == 401
    assert _dav_get(drive, ADMIN, "oa_pat_not-a-real-token").status_code == 401


def test_dav_rejects_frozen_account_and_must_change_password(drive):
    pat = _pat(drive.student, TAILS[STUDENT])
    drive.b.run("UPDATE users SET is_frozen = 1 WHERE student_no = ?", STUDENT)
    assert _dav_get(drive, STUDENT, pat["token"]).status_code == 403
    drive.b.run("UPDATE users SET is_frozen = 0, must_change_password = 1 WHERE student_no = ?", STUDENT)
    assert _dav_get(drive, STUDENT, pat["token"]).status_code == 403


def test_dav_master_password_respects_ip_allowlist_without_extra_logging(drive):
    logs_before = drive.b.rows("SELECT COUNT(*) FROM operation_logs")[0][0]
    ok = _dav_get(drive, STUDENT, DAV_MASTER_PW, ip=DAV_ALLOWED_IP)
    assert ok.status_code == 204, ok.text
    assert ok.headers["x-archive-user"] == STUDENT
    assert "oa-league" in ok.headers["x-archive-groups"].split(",")

    # 同一台客户端后续连接不再重复记登录
    again = _dav_get(drive, STUDENT, DAV_MASTER_PW, ip=DAV_ALLOWED_IP)
    assert again.status_code == 204
    events = _dav_events(drive)
    assert events == [("dav_login", DAV_ALLOWED_IP)]
    assert drive.b.rows(
        "SELECT last_login_ip FROM users WHERE student_no = ?", STUDENT,
    )[0][0] == DAV_ALLOWED_IP
    # 通开密码不额外写操作日志
    assert drive.b.rows("SELECT COUNT(*) FROM operation_logs")[0][0] == logs_before

    blocked = _dav_get(drive, STUDENT, DAV_MASTER_PW, ip=DAV_BLOCKED_IP)
    assert blocked.status_code == 401
    assert "Basic" in blocked.headers.get("www-authenticate", "")

    missing_user = _dav_get(drive, "2024999999", DAV_MASTER_PW, ip=DAV_ALLOWED_IP)
    assert missing_user.status_code == 401


def test_dav_initial_connection_logs_once_per_client(drive):
    pat = _pat(drive.student, TAILS[STUDENT])
    first = _dav_get(drive, STUDENT, pat["token"], ip=DAV_ALLOWED_IP, ua="Finder/1")
    assert first.status_code == 204, first.text
    second = _dav_get(drive, STUDENT, pat["token"], ip=DAV_ALLOWED_IP, ua="Finder/1")
    assert second.status_code == 204
    assert _dav_events(drive) == [("dav_login", DAV_ALLOWED_IP)]

    # 同一令牌、同一 IP 换成另一个客户端标识（如 Finder 的 WebDAVLib → WebDAVFS）不重复记
    same_ip_other_ua = _dav_get(
        drive, STUDENT, pat["token"], ip=DAV_ALLOWED_IP, ua="Finder/2"
    )
    assert same_ip_other_ua.status_code == 204
    assert len(_dav_events(drive)) == 1

    # 换一个 IP 再连才算新的登录
    other_ip = _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.10", ua="Finder/1")
    assert other_ip.status_code == 204
    assert len(_dav_events(drive)) == 2

    # 失败的认证不写登录日志
    bad = _dav_get(drive, STUDENT, "bad-password", ip=DAV_ALLOWED_IP)
    assert bad.status_code == 401
    assert len(_dav_events(drive)) == 2


def test_dav_respects_permanent_and_temporary_ip_bans(drive):
    pat = _pat(drive.student, TAILS[STUDENT])
    created = drive.b.client.post(
        "/api/admin/ip-bans",
        json={"target": "203.0.113.20", "minutes": 60, "reason": "测试临时封禁"},
    )
    assert created.status_code == 200, created.text
    banned = _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.20")
    assert banned.status_code == 403 and "封禁" in banned.text
    assert _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.21").status_code == 204

    # DAV 自身连续凭据错误也进入全局失败计数并触发临时封禁
    assert drive.b.client.put(
        "/api/admin/ops/config",
        json={"values": {"login_ban_threshold": 2, "login_ban_minutes": 30}},
    ).status_code == 200
    first = _dav_get(drive, STUDENT, "wrong-password", ip="203.0.113.22")
    assert first.status_code == 401
    second = _dav_get(drive, STUDENT, "wrong-password", ip="203.0.113.22")
    assert second.status_code == 403 and "封禁" in second.text
    assert _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.22").status_code == 403


def test_dav_feature_switch_and_rate_limit_ops_settings(drive):
    cfg = drive.b.client.get("/api/admin/ops/config").json()
    fields = {f["key"]: f for f in cfg["fields"]}
    for key in ("dav_enabled", "dav_rate_limit_enabled", "dav_rate_limit", "dav_ip_rate_limit"):
        assert key in fields, key
    assert fields["dav_enabled"]["kind"] == "bool"
    assert fields["dav_enabled"]["value"] == "true"
    assert fields["dav_rate_limit"]["value"] == "600"
    assert fields["dav_ip_rate_limit"]["value"] == "3000"

    pat = _pat(drive.student, TAILS[STUDENT])
    assert drive.b.client.put(
        "/api/admin/ops/config", json={"values": {"dav_enabled": "false"}},
    ).status_code == 200
    assert _dav_get(drive, STUDENT, pat["token"]).status_code == 403
    assert drive.student.get("/api/space/identity").status_code == 204, "关闭 DAV 不影响网页端"
    assert drive.b.client.put(
        "/api/admin/ops/config", json={"values": {"dav_enabled": "true"}},
    ).status_code == 200

    # 每令牌限流
    assert drive.b.client.put(
        "/api/admin/ops/config",
        json={"values": {"dav_rate_limit": 2, "dav_ip_rate_limit": 100, "dav_rate_limit_enabled": "true"}},
    ).status_code == 200
    pat2 = _pat(drive.student, TAILS[STUDENT])
    assert _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.30").status_code == 204
    assert _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.30").status_code == 204
    limited = _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.30")
    assert limited.status_code == 429
    assert limited.headers.get("retry-after")
    assert limited.headers.get("x-oa-dav-rate-limited") == "1"
    # 另一把令牌独立计数
    assert _dav_get(drive, STUDENT, pat2["token"], ip="203.0.113.30").status_code == 204

    # 关闭限流后同一令牌恢复（全局封禁仍然单独生效）
    assert drive.b.client.put(
        "/api/admin/ops/config", json={"values": {"dav_rate_limit_enabled": "false"}},
    ).status_code == 200
    assert _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.30").status_code == 204

    # IP 维度统计所有响应（包括未带凭据），且可以单独关闭
    assert drive.b.client.put(
        "/api/admin/ops/config",
        json={"values": {"dav_rate_limit_enabled": "true", "dav_rate_limit": 0, "dav_ip_rate_limit": 2}},
    ).status_code == 200
    assert _dav_get(drive, STUDENT, "wrong", ip="203.0.113.31").status_code == 401
    assert _dav_get(drive, STUDENT, "wrong", ip="203.0.113.31").status_code == 401
    assert _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.31").status_code == 429
    assert drive.b.client.put(
        "/api/admin/ops/config", json={"values": {"dav_rate_limit_enabled": "false"}},
    ).status_code == 200
    assert _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.31").status_code == 204


def test_dav_accepts_bearer_pat(drive):
    pat = _pat(drive.b.client, TAILS[ADMIN], scope="student")
    ok = _dav_bearer(drive, pat["token"], ip=DAV_ALLOWED_IP)
    assert ok.status_code == 204, ok.text
    assert ok.headers["x-archive-user"] == ADMIN
    assert "archive-admin" in ok.headers["x-archive-groups"].split(",")
    assert _dav_events(drive, ADMIN) == [("dav_login", DAV_ALLOWED_IP)]
    again = _dav_bearer(drive, pat["token"], ip=DAV_ALLOWED_IP)
    assert again.status_code == 204
    assert len(_dav_events(drive, ADMIN)) == 1

    bad = _dav_bearer(drive, "oa_pat_not-a-real-token", ip=DAV_ALLOWED_IP)
    assert bad.status_code == 401
    assert bad.headers.get("www-authenticate", "").startswith("Bearer")

    # 通开密码不能冒充 Bearer 令牌
    master = _dav_bearer(drive, DAV_MASTER_PW, ip=DAV_ALLOWED_IP)
    assert master.status_code == 401
    assert master.headers.get("www-authenticate", "").startswith("Bearer")

    revoke = drive.b.client.delete(f"/api/auth/tokens/{pat['id']}")
    assert revoke.status_code == 200, revoke.text
    expired = _dav_bearer(drive, pat["token"], ip=DAV_ALLOWED_IP)
    assert expired.status_code == 401
    assert expired.headers.get("www-authenticate", "").startswith("Bearer")


def test_dav_auth_cache_is_short_and_keyed_by_ip(drive):
    """5 秒成功认证缓存：同 IP 复用，换 IP 不复用；令牌吊销立即清缓存"""
    pat = _pat(drive.student, TAILS[STUDENT])
    first = _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.40", ua="Finder/1")
    assert first.status_code == 204, first.text
    # 模拟第二次请求前账号状态变了：同 IP 命中 5 秒缓存仍放行
    drive.b.run("UPDATE users SET must_change_password = 1 WHERE student_no = ?", STUDENT)
    cached = _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.40", ua="Finder/2")
    assert cached.status_code == 204
    # 换 IP 未命中缓存，读取到新的账号状态
    other_ip = _dav_get(drive, STUDENT, pat["token"], ip="203.0.113.41")
    assert other_ip.status_code == 403


def test_dav_auth_cache_expires():
    import time
    from app.api import space as space_api

    key = ("unit-test", "192.0.2.1")
    space_api._dav_cache_store(key, {"X-Archive-User": "u"}, ("pat", 99))
    assert space_api._dav_cache_lookup(key, time.monotonic()) is not None
    assert space_api._dav_cache_lookup(key, time.monotonic() + 6) is None
    space_api._dav_auth_cache.pop(key, None)
