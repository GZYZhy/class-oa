"""管理员向个人空间单次下发文件

用本地假 Quantum 网关卡住 /space/_user 请求，验证：
  * 单文件下发、默认目录 /个人空间/下发文件、同名覆盖、50MB 上限
  * 成功/失败逐个反馈、留样可下载、操作日志
  * 通知开关：勾选写站内信，取消不写
  * 非管理员、云盘关闭时的拒绝

    cd backend && python -m pytest tests/test_personal_push.py -q
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import pytest

PW = "initpass123"
ADMIN_NO = "2024000001"
STUDENT1 = "2024000002"
STUDENT2 = "2024000003"
FILE_BYTES = b"%PDF-1.4 personal push payload"


class _QuantumHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        rec = {
            "path": parsed.path,
            "query": {k: v[0] for k, v in parse_qs(parsed.query).items()},
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        }
        self.server.records.append(rec)
        status = 200
        payload = b"{}"
        target_path = rec["query"].get("path", "")
        user = rec["headers"].get("x-oa-archive-user")
        if rec["query"].get("isDir") == "true" and user in self.server.dir_conflicts:
            status = 409
            payload = b''
        else:
            for (fuser, needle), code in list(self.server.failures.items()):
                if user == fuser and needle in target_path:
                    status = code
                    payload = b'{"message":"mock failure"}'
                    break
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


@pytest.fixture
def quantum_mock():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _QuantumHandler)
    server.records = []
    server.failures = {}
    server.dir_conflicts = set()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def b(backend, quantum_mock, tmp_path):
    port = quantum_mock.server_address[1]
    inst = backend(
        db="personal-push.db",
        BOOTSTRAP_PASSWORD=PW,
        OA_SPACE_GATEWAY=f"http://127.0.0.1:{port}",
        OA_SPACE_SYNC_SECRET="test-sync-secret",
        OA_SPACE_SYNC_SECRET_FILE="",
        PUSH_DIR=str(tmp_path / "personal_push"),
    )
    assert inst.login(password=PW).status_code == 200
    r = inst.client.post("/api/students", json={
        "student_no": ADMIN_NO, "name": "管理员", "id_card": "110101200601010001",
    })
    assert r.status_code == 200, r.text
    r = inst.client.post("/api/setup/finish", json={"admin_student_no": ADMIN_NO})
    assert r.status_code == 200, r.text
    inst.logout()
    assert inst.login(ADMIN_NO, "010001").status_code == 200
    for no, name, card in (
        (STUDENT1, "张三", "110101200602020001"),
        (STUDENT2, "李四", "110101200603030002"),
    ):
        r = inst.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": card,
        })
        assert r.status_code == 200, r.text
    return inst


def _push(b, targets=None, *, filename="下发通知.pdf", content=FILE_BYTES,
          target_dir=None, notify_flag=True):
    data = {
        "targets": json.dumps(targets if targets is not None else [STUDENT1, STUDENT2]),
        "notify": "true" if notify_flag else "false",
    }
    if target_dir is not None:
        data["target_dir"] = target_dir
    return b.client.post(
        "/api/space/pushes",
        data=data,
        files={"file": (filename, content, "application/pdf")},
    )


def _recs(mock, user):
    return [r for r in mock.records if r["headers"].get("x-oa-archive-user") == user]


def test_push_single_file_default_dir_and_overwrite(b, quantum_mock):
    r = _push(b)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["filename"] == "下发通知.pdf"
    assert body["target_dir"] == "下发文件"
    assert body["size"] == len(FILE_BYTES)
    assert body["notified"] is True
    assert body["success_count"] == 2 and body["failure_count"] == 0
    assert {item["student_no"] for item in body["results"]} == {STUDENT1, STUDENT2}
    assert all(item["success"] for item in body["results"])

    for no in (STUDENT1, STUDENT2):
        recs = _recs(quantum_mock, no)
        assert len(recs) == 2
        dir_rec, file_rec = recs
        assert dir_rec["path"] == "/space/_user/api/resources"
        assert dir_rec["query"] == {
            "source": "个人空间", "path": "/下发文件", "isDir": "true",
        }
        assert dir_rec["headers"]["x-oa-archive-sync"] == "test-sync-secret"
        assert "oa-member" in dir_rec["headers"]["x-oa-archive-groups"]

        assert file_rec["query"] == {
            "source": "个人空间", "path": "/下发文件/下发通知.pdf", "override": "true",
        }
        assert file_rec["body"] == FILE_BYTES
        assert file_rec["headers"]["x-file-total-size"] == str(len(FILE_BYTES))

    # 留样：列表里能查到，下载回来是当时下发的原件
    samples = b.client.get("/api/space/pushes")
    assert samples.status_code == 200, samples.text
    rows = samples.json()
    assert len(rows) == 1
    sample = rows[0]
    assert sample["filename"] == "下发通知.pdf"
    assert sample["download_url"] == f"/api/space/pushes/{body['id']}/download"
    assert sample["created_by_no"] == ADMIN_NO
    assert sample["created_by_name"] == "管理员"
    download = b.client.get(sample["download_url"])
    assert download.status_code == 200
    assert download.content == FILE_BYTES

    # 操作日志
    action, target, detail = b.rows(
        "SELECT action, target, detail FROM operation_logs WHERE action = ? ORDER BY id DESC LIMIT 1",
        "下发文件到个人空间",
    )[0]
    assert target == "个人空间/下发文件/下发通知.pdf"
    assert "成功 2 人，失败 0 人" in detail and "发送通知" in detail

    # 同名再次下发：仍然 override=true，留样各存一份
    changed = b"new file bytes"
    r2 = _push(b, [STUDENT1], filename="下发通知.pdf", content=changed)
    assert r2.status_code == 200, r2.text
    assert r2.json()["success_count"] == 1
    latest_file = _recs(quantum_mock, STUDENT1)[-1]
    assert latest_file["query"]["override"] == "true"
    assert latest_file["query"]["path"] == "/下发文件/下发通知.pdf"
    assert latest_file["body"] == changed
    assert b.client.get(latest_file and r2.json()["download_url"]).content == changed
    assert len(b.client.get("/api/space/pushes").json()) == 2


def test_notify_toggle_controls_inbox(b, quantum_mock):
    r = _push(b)
    assert r.status_code == 200
    inbox = b.rows(
        "SELECT student_no, title, body, page FROM inbox_messages ORDER BY student_no"
    )
    assert [row[0] for row in inbox] == [STUDENT1, STUDENT2]
    assert all("下发通知.pdf" in row[1] and "下发通知.pdf" in row[2] for row in inbox)
    expected_page = "/space?path=" + quote("个人空间/下发文件/下发通知.pdf", safe="")
    assert all(row[3] == expected_page for row in inbox)

    before = len(inbox)
    r2 = _push(b, [STUDENT1], filename="不通知.txt", content=b"quiet", notify_flag=False)
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["notified"] is False
    assert body["success_count"] == 1
    assert len(b.rows("SELECT id FROM inbox_messages")) == before
    detail = b.rows(
        "SELECT detail FROM operation_logs WHERE action = ? ORDER BY id DESC LIMIT 1",
        "下发文件到个人空间",
    )[0][0]
    assert "不发送通知" in detail


def test_partial_failure_reports_reason_and_keeps_sample(b, quantum_mock):
    quantum_mock.failures[(STUDENT1, "/失败.pdf")] = 507
    r = _push(b, [STUDENT1, STUDENT2, "99999999999"], filename="失败.pdf", content=b"x")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success_count"] == 1
    assert body["failure_count"] == 2
    by_no = {item["student_no"]: item for item in body["results"]}
    assert by_no[STUDENT1]["success"] is False
    assert by_no[STUDENT1]["error"] == "个人空间配额不足"
    assert by_no[STUDENT2]["success"] is True
    assert by_no["99999999999"]["success"] is False
    assert by_no["99999999999"]["error"] == "账号不存在"

    # 只通知成功的人；失败不写站内信
    inbox = b.rows("SELECT student_no FROM inbox_messages")
    assert [row[0] for row in inbox] == [STUDENT2]
    # 留样和日志仍然保留
    assert b.client.get(body["download_url"]).content == b"x"
    detail = b.rows(
        "SELECT detail FROM operation_logs WHERE action = ? ORDER BY id DESC LIMIT 1",
        "下发文件到个人空间",
    )[0][0]
    assert "成功 1 人，失败 2 人" in detail
    assert STUDENT1 in detail and "99999999999" in detail


def test_validation_and_permissions(b, quantum_mock):
    assert _push(b, target_dir="../秘密").status_code == 400
    assert _push(b, targets=[]).status_code == 400
    # 非管理员不能下发、看留样
    r = b.client.post("/api/students", json={
        "student_no": "2024000004", "name": "王五", "id_card": "110101200604040003",
    })
    assert r.status_code == 200
    b.logout()
    assert b.login("2024000004", "040003").status_code == 200
    assert _push(b).status_code == 403
    assert b.client.get("/api/space/pushes").status_code == 403


def test_50mb_limit(b, quantum_mock):
    r = _push(b, [STUDENT1], filename="超大.pdf", content=b"x" * (50 * 1024 * 1024 + 1))
    assert r.status_code == 400
    assert "50MB" in r.json()["detail"]
    assert not b.rows("SELECT id FROM personal_push_batches")


def test_archive_disabled_rejects_push(b, quantum_mock):
    limits = b.client.get("/api/space/limits").json()
    limits["enabled"] = False
    r = b.client.put("/api/space/limits", json=limits)
    assert r.status_code == 200, r.text
    r = _push(b)
    assert r.status_code == 403
    assert r.json()["detail"] == "班级云盘已关闭"


def test_nested_target_dir_creates_and_existing_dir_conflict_continues(b, quantum_mock):
    """目标目录支持 A/B 多层；已存在目录（409）不影响继续写文件"""
    quantum_mock.dir_conflicts.add(STUDENT1)
    r = _push(b, [STUDENT1], filename="深目录.pdf", content=b"nested", target_dir="A/B")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success_count"] == 1 and body["failure_count"] == 0
    assert body["target_dir"] == "A/B"
    dir_rec, file_rec = _recs(quantum_mock, STUDENT1)
    assert dir_rec["query"] == {"source": "个人空间", "path": "/A/B", "isDir": "true"}
    assert file_rec["query"] == {
        "source": "个人空间", "path": "/A/B/深目录.pdf", "override": "true",
    }
    assert file_rec["body"] == b"nested"


def test_admin_users_exposes_league_member_for_target_filter(b, quantum_mock):
    b.run("UPDATE students SET political_status = ? WHERE student_no = ?", "共青团员", STUDENT2)
    users = b.client.get("/api/admin/users").json()
    by_no = {row["student_no"]: row for row in users}
    assert by_no[STUDENT2]["is_league_member"] is True
    assert by_no[STUDENT1]["is_league_member"] is False
    assert by_no[ADMIN_NO]["is_league_member"] is False
