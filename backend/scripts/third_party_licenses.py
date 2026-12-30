"""将当前 Python 环境的第三方许可、署名文件和字体许可汇总到发布产物。"""

import re
import sys
from importlib.metadata import distributions
from pathlib import Path
from sysconfig import get_path

ROOT = Path(__file__).resolve().parents[1]
NOTICE_NAME = re.compile(
    r"^(licen[cs]es?|copying|notice|copyright|authors|third.?party.?notices)(?:$|[._-])", re.I
)


def build_notices(output: Path) -> None:
    index = []
    sections = []
    for package in sorted(distributions(), key=lambda item: item.metadata["Name"].lower()):
        metadata = package.metadata
        name = re.sub(r"[-_.]+", "-", metadata["Name"].lower())
        version = package.version
        classifiers = ", ".join(
            classifier.split(" :: ")[-1]
            for classifier in metadata.get_all("Classifier", [])
            if classifier.startswith("License :: ")
        )
        license_name = metadata.get("License-Expression") or classifiers or (
            metadata.get("License") or "见许可正文"
        ).strip().split("\n", 1)[0]

        files = {}
        for path in package.files or []:
            if NOTICE_NAME.match(path.name):
                installed = package.locate_file(path)
                if installed.is_file():
                    files[str(path)] = installed
        supplemental = ROOT / "licenses" / name / version
        for path in supplemental.glob("*"):
            if path.is_file() and NOTICE_NAME.match(path.name):
                files[str(path.relative_to(ROOT))] = path
        if not files:
            raise SystemExit(f"未找到随包许可，请核对上游原文：{name}=={version}")

        heading = f"{name}=={version} · {license_name}"
        index.append(f"{heading} · https://pypi.org/project/{name}/{version}/")
        sections.extend(["", heading, "=" * 64])
        for filename, path in sorted(files.items()):
            sections.extend(["", filename, path.read_text(encoding="utf-8-sig")])

    python_license = Path(get_path("stdlib")) / "LICENSE.txt"
    if python_license.is_file():
        sections.extend([
            "", f"CPython {sys.version.split()[0]}", "=" * 64, python_license.read_text(encoding="utf-8"),
        ])

    sections.extend(["", "随镜像分发的字体 · OFL-1.1", "=" * 64])
    for path in sorted((ROOT / "assets" / "fonts").glob("OFL-*.txt")):
        sections.extend(["", str(path.relative_to(ROOT)), path.read_text(encoding="utf-8")])

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join([
        "class-oa 后端第三方软件与许可",
        "版本依据生成时实际安装的 Python 包。Debian 包的版权正文位于 /usr/share/doc/。",
        "", *index, *sections, "",
    ]), encoding="utf-8")


if __name__ == "__main__":
    build_notices(Path(sys.argv[1]))
