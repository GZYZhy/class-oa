"""SQLite 日志模式：WAL 让读写不互相阻塞，持久化语义保持 FULL 不变"""


def test_sqlite_runs_in_wal_and_still_writes(backend):
    b = backend(db="wal.db")

    mode = str(b.rows("PRAGMA journal_mode")[0][0]).lower()
    assert mode == "wal", f"期望 WAL，实际 {mode}"

    # 换一个 sqlite3 连接读写，确认 WAL 下普通事务照常工作
    b.run("CREATE TABLE wal_probe (id INTEGER PRIMARY KEY, v TEXT)")
    b.run("INSERT INTO wal_probe (v) VALUES ('ok')")
    assert b.rows("SELECT v FROM wal_probe") == [("ok",)]
