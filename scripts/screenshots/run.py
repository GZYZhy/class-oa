"""隔离准备、实际拍摄、检查并压缩更新全部帮助截图。"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parent
PARSER = argparse.ArgumentParser(description=__doc__)
PARSER.add_argument(
    "--apply",
    action="store_true",
    help="全部任务成功后，将 WebP 更新到主仓库；默认仅保存在演示目录中供审阅",
)
PARSER.add_argument("selection", nargs="?", help="只拍摄指定的截图组或文件名")
args = PARSER.parse_args()
selection = args.selection
if selection:
    jobs = json.loads((SCRIPTS / "manifest.json").read_text())
    if not any(selection in (job["group"], job["name"]) for job in jobs):
        PARSER.error(f"没有匹配的截图组或文件名：{selection}")
for port in [8189, 5191]:
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            raise SystemExit(
                f"本地端口 {port} 已被使用，请停止占用该端口的演示服务后重试"
            )
root = Path(tempfile.mkdtemp(prefix="class-oa-shots-"))
env = {
    **os.environ,
    "SCREENSHOT_DIR": str(root),
    "DATABASE_URL": f"sqlite:///{root}/demo.db",
    "BOOTSTRAP_PASSWORD": "Demo2026",
    "MASTER_PASSWORD": "",
    "WEATHER_LAT": "",
    "WEATHER_LON": "",
    "WEATHER_NOTIFY_SCHEDULER": "0",
    "PUBLIC_BASE_URL": "http://127.0.0.1:5191",
    "COOKIE_SECURE": "false",
    "SITE_VISITS_FILE": str(root / "visits.json"),
}
for key in [
    "PHOTO_DIR",
    "LEAVE_DIR",
    "EV_PASS_DIR",
    "CERT_ATTACH_DIR",
    "CERT_RESULT_DIR",
    "FEEDBACK_DIR",
    "RESOURCE_DIR",
    "NOTICE_ATTACH_DIR",
    "ANNOUNCEMENT_DIR",
    "COLLECTION_FILE_DIR",
    "EXPORT_DIR",
]:
    env[key] = str(root / key.lower())
shutil.copytree(REPO / "backend/app", root / "backend/app")
shutil.copytree(REPO / "backend/assets", root / "backend/assets")
startup = root / "start.py"
startup.write_text(
    "import sys\nsys.path.insert(0,"
    + repr(str(root / "backend"))
    + ")\nfrom app.main import app\nimport uvicorn\nuvicorn.run(app,host='127.0.0.1',port=8189,log_level='warning')\n"
)
services = []


def run(command):
    subprocess.run(command, cwd=REPO, env=env, check=True)


try:
    run(["npm", "--prefix", "frontend", "run", "build"])
    log = (root / "backend.log").open("w")
    services.append(
        subprocess.Popen(
            [sys.executable, str(startup)],
            cwd=root,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    )
    for _ in range(120):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8189/api/health", timeout=1):
                break
        except OSError:
            if services[0].poll() is not None:
                raise RuntimeError(f"演示服务启动失败，查看 {root}/backend.log")
            time.sleep(0.25)
    else:
        raise RuntimeError("演示后端启动超时")
    run([sys.executable, str(SCRIPTS / "seed.py")])
    run([sys.executable, str(SCRIPTS / "enrich.py")])
    services.append(
        subprocess.Popen(["node", str(SCRIPTS / "serve.mjs")], cwd=REPO, env=env)
    )
    time.sleep(0.5)
    run(["node", str(SCRIPTS / "capture.mjs"), *([selection] if selection else [])])
    report = json.loads((root / f"report-{selection or 'all'}.json").read_text())
    failed = [item["name"] for item in report["report"] if not item["ok"]]
    if failed or report["errors"]:
        raise RuntimeError(
            f"截图检查失败：{failed}，页面错误：{report['errors']}；原截图未替换"
        )
    from PIL import Image

    output = REPO / "frontend/public/help-media" if args.apply else root / "webp"
    output.mkdir(exist_ok=True)
    for item in report["report"]:
        with Image.open(root / (item["name"] + ".png")) as im:
            im.convert("RGB").save(
                output / (item["name"] + ".webp"), "WEBP", quality=82, method=6
            )
    print(
        f"已拍摄并压缩 {len(report['report'])} 张截图；输出：{output}；演示记录：{root}",
        flush=True,
    )
finally:
    for service in reversed(services):
        service.terminate()
    for service in services:
        try:
            service.wait(timeout=5)
        except subprocess.TimeoutExpired:
            service.kill()
