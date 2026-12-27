"""Check prebuilt review pages by content, even if extraction changed timestamps."""
from hashlib import sha256
from pathlib import Path

STAMP = "housemind-build.sha256"


def inputs(front: Path):
    for name in ("package.json", "pnpm-lock.yaml", "vite.config.ts", "index.html"):
        yield front / name
    for name in ("src", "public"):
        yield from (front / name).rglob("*")


def _files(paths):
    return sorted(path for path in paths if path.is_file() and not path.name.startswith("."))


def fingerprint(front: Path):
    digest = sha256()
    dist = front / "dist"
    for path in _files([*inputs(front), *dist.rglob("*")]):
        if path != dist / STAMP:
            digest.update(path.relative_to(front).as_posix().encode("utf8") + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def ready(front: Path) -> bool:
    dist = front / "dist"
    index, stamp = dist / "index.html", dist / STAMP
    if not index.is_file() or not any((dist / "assets").glob("*.js")):
        return False
    if stamp.is_file():
        return stamp.read_bytes().strip() == fingerprint(front).encode("ascii")
    built = index.stat().st_mtime_ns
    return all(path.stat().st_mtime_ns <= built for path in _files(inputs(front)))
