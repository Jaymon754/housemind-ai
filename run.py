"""Run the local HouseMind site from PyCharm or a terminal."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "02_项目源码"
FRONTEND = ROOT / "frontend"


def prepare_frontend() -> None:
    index = FRONTEND / "dist/index.html"
    sources = [FRONTEND / name for name in ("package.json", "pnpm-lock.yaml", "vite.config.ts", "index.html")]
    for directory in ("src", "public"):
        sources.extend((FRONTEND / directory).rglob("*"))
    if index.is_file() and (index.parent / "assets").is_dir():
        built = index.stat().st_mtime_ns
        if not any(path.is_file() and path.stat().st_mtime_ns > built for path in sources):
            return

    node = shutil.which("node")
    if not node:
        raise SystemExit("需要构建前端。请安装 Node.js 22，并确保 PyCharm 能从 PATH 找到 node。")
    vite = FRONTEND / "node_modules/vite/bin/vite.js"
    if not vite.is_file():
        pnpm = shutil.which("pnpm")
        if not pnpm:
            raise SystemExit("首次构建需要 pnpm。请先安装 pnpm 并在 frontend 目录执行 pnpm install。")
        subprocess.run([pnpm, "install", "--frozen-lockfile"], cwd=FRONTEND, check=True)
    print("正在检查类型并构建新版页面…", flush=True)
    subprocess.run([node, "node_modules/vue-tsc/bin/vue-tsc.js", "-b"], cwd=FRONTEND, check=True)
    subprocess.run([node, str(vite), "build"], cwd=FRONTEND, check=True)


def main() -> None:
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    try:
        import uvicorn
        from backend.app.core.config import settings
        from ml.beijing import MODEL_PATH
    except ModuleNotFoundError as exc:
        raise SystemExit(
            f"当前解释器 {sys.executable} 缺少 {exc.name}。请在 PyCharm 选择项目的 .venv，"
            "并在传智杯根目录执行 python -m pip install -r 02_项目源码/backend/requirements.txt。"
        ) from exc

    prepare_frontend()
    if not MODEL_PATH.is_file():
        print("首次准备北京历史模型，需下载并校验约 33 MB 成交快照。", flush=True)
        subprocess.run([sys.executable, "-m", "ml.train_beijing"], check=True)

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None):
            try:
                await super().startup(sockets)
            except SystemExit:
                print(f"无法监听 {settings.host}:{settings.port}。若已有运行窗口，请使用该窗口显示的地址，或设置 PORT 后再启动。", file=sys.stderr)
                raise
            if self.started:
                host = "127.0.0.1" if settings.host == "0.0.0.0" else settings.host
                if ":" in host:
                    host = f"[{host}]"
                port = self.servers[0].sockets[0].getsockname()[1]
                print(f"\nHouseMind 已启动，请打开 http://{host}:{port}/beijing", flush=True)
                print("使用期间请保持此运行窗口开启。按 Ctrl+C 或停止按钮关闭服务。\n", flush=True)

    config = uvicorn.Config("backend.main:app", host=settings.host, port=settings.port)
    LocalServer(config).run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已停止 HouseMind。")
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"启动准备失败，请查看上方输出。失败步骤为 {' '.join(exc.cmd)}") from exc
