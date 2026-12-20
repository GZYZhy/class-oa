from types import SimpleNamespace

from app.api.work_archive import _archive_username


def name(value: str) -> str:
    return _archive_username(SimpleNamespace(student_no=value))


def test_normal_account_names_keep_existing_mapping():
    assert name("2024000001") == "2024000001"
    assert name("teacher@example.com") == "teacher%40example.com"
    assert name("a/b") == "a%2Fb"


def test_reserved_anonymous_names_are_distinct():
    values = ["anonymous", "Anonymous", "ANONYMOUS", "oa-anonymous", "OA-ANONYMOUS"]
    mapped = [name(value) for value in values]

    assert len(set(mapped)) == len(values)
    assert "oa-anonymous" not in mapped
    # 原始百分号仍会被编码，不能伪造上述特殊映射。
    assert name("%61nonymous") not in mapped
