"""Build the review archive with the same layout as the local workspace."""
from pathlib import Path
import sys
import os

from dotenv import dotenv_values
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
SUBMISSION = ROOT / "01_国赛提交"
SOURCE = ROOT / "02_项目源码"
DOCS = ROOT / "03_文档与答辩"
sys.path.insert(0, str(SOURCE))
from scripts.frontend_bundle import STAMP, fingerprint, ready  # noqa: E402
ARCHIVE = SUBMISSION / "HouseMind_AI_国赛项目_1.8_2026-12-27.zip"


def collect():
    """Include only source trees, published materials and required runtime artifacts."""
    for name in ("run.py", "README.md", "Makefile", "LICENSE", "docker-compose.yml",
                 ".env.example", ".gitignore", ".pytest.ini", ".github/workflows/review.yml"):
        yield ROOT / name
    yield SUBMISSION / "HouseMind_AI_国赛技术文档.pdf"
    # The competition accepts a separate public playback link for the demo.
    yield from DOCS.glob("*.md")
    yield from (DOCS / "制作素材").rglob("*")
    for name in ("Dockerfile", ".dockerignore", "requirements-dev.txt", "backend/requirements.txt",
                 "backend/data/beijing/model.joblib", "backend/data/beijing/metrics.json"):
        yield SOURCE / name
    yield from (SOURCE / "backend").glob("*.py")
    for subdir in ("backend/app", "tests", "scripts", "ml", "knowledge_base", "Datasets"):
        yield from (SOURCE / subdir).rglob("*")
    front = SOURCE / "frontend"
    for pattern in ("*.ts", "*.js", "*.json", "*.yaml", "index.html"):
        yield from front.glob(pattern)
    for subdir in ("src", "public", "tests"):
        yield from (front / subdir).rglob("*")
    # Keep the prebuilt entry point newer than its inputs even for sequential extractors.
    for file in (front / "dist").rglob("*"):
        if file != front / "dist/index.html":
            yield file
    yield front / "dist/index.html"


def main():
    front = SOURCE / "frontend"
    if not ready(front):
        raise SystemExit("前端产物缺失或已过期，请先执行 make build。")
    skip_dirs = {"__pycache__", ".idea", ".pytest_cache", ".git", "node_modules", ".venv", "uploads"}
    skip_types = {".sqlite", ".sqlite3", ".db", ".ses", ".log", ".zip", ".pyc", ".tsbuildinfo", ".key", ".pem"}
    local = dotenv_values(ROOT / ".env")
    protected = {s.strip().encode() for key in ("DEEPSEEK_API_KEY", "VISION_API_KEY")
                 for s in (local.get(key), os.environ.get(key)) if s and len(s.strip()) >= 12}
    with TemporaryDirectory(dir=SUBMISSION) as tmp:
        target = Path(tmp) / ARCHIVE.name
        with ZipFile(target, "w", ZIP_DEFLATED) as archive:
            for file in collect():
                rel = file.relative_to(ROOT)
                if file.name == STAMP or file.is_dir() or skip_dirs.intersection(rel.parts) or file.suffix in skip_types:
                    continue
                if any(part.startswith(".") and part != ".github" for part in rel.parts[:-1]):
                    continue
                if file.name.startswith(".") and file.name not in {".env.example", ".gitignore", ".dockerignore", ".pytest.ini"}:
                    continue
                if file.name.startswith(("private-", "wangjing-", "receipts-")) or file.name == "receipts.csv":
                    continue
                if file.resolve() != file:
                    raise ValueError(f"请核对符号链接 {rel}")
                archive.write(file, "HouseMind_AI/" + rel.as_posix())
            archive.writestr("HouseMind_AI/02_项目源码/frontend/dist/" + STAMP, fingerprint(front))
        with ZipFile(target) as archive:
            if bad := archive.testzip():
                raise ValueError(f"压缩包校验失败 {bad}")
            for name in archive.namelist():
                if protected:
                    contents = archive.read(name)
                    if any(value in contents for value in protected):
                        raise ValueError("检测到配置中的密钥，已停止打包")
            print(f"已校验 {len(archive.namelist())} 个文件")
        target.replace(ARCHIVE)
    print(ARCHIVE)


if __name__ == "__main__":
    main()
