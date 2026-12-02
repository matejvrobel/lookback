"""Local development entry point.

    uv run app                  backend on :8765 + Vite dev server with hot reload on :5173
    uv run app --no-frontend    backend only
    uv run app build            build the frontend into frontend/dist (served by the backend on :8765)

Everything goes through the single `app` launcher on purpose: Windows Smart App
Control judges every generated .exe launcher separately and may block new ones.
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"
VITE_PORT = 5173

DEV_DEFAULTS = {
    "LOOKBACK_CONFIG_DIR": ROOT / "dev" / "config",
    "LOOKBACK_CACHE_DIR": ROOT / "dev" / "cache",
    "LOOKBACK_MEDIA_DIR": ROOT / "recordings",
    "LOOKBACK_STATIC_DIR": FRONTEND_DIR / "dist",
}


def find_npm() -> str:
    # node/npm from the nodejs-wheel dev dependency live next to this environment's python,
    # which is on PATH under `uv run` but not when the launcher is started directly.
    scripts = sysconfig.get_path("scripts")
    if scripts not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = scripts + os.pathsep + os.environ.get("PATH", "")
    npm = shutil.which("npm")
    if npm is None:
        sys.exit("npm was not found. Run `uv sync` (it installs Node.js into .venv) and try again.")
    return npm


def npm_install(npm: str, force: bool = False) -> None:
    if force or not (FRONTEND_DIR / "node_modules").is_dir():
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=FRONTEND_DIR, check=True)


def start_vite(npm: str, backend_port: int) -> subprocess.Popen:
    env = {**os.environ, "LOOKBACK_API_URL": f"http://127.0.0.1:{backend_port}"}
    return subprocess.Popen(
        [npm, "run", "dev", "--", "--port", str(VITE_PORT), "--strictPort"],
        cwd=FRONTEND_DIR,
        env=env,
        start_new_session=os.name != "nt",
    )


def stop_process_tree(proc: subprocess.Popen) -> None:
    """npm runs node in child processes, so the whole tree has to go."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def serve(args: argparse.Namespace) -> None:
    import uvicorn

    # LOOKBACK_* variables already set in the environment take precedence.
    for name, path in DEV_DEFAULTS.items():
        os.environ.setdefault(name, str(path))

    vite = None
    if args.frontend:
        npm = find_npm()
        try:
            npm_install(npm)
        except subprocess.CalledProcessError as exc:
            sys.exit(exc.returncode)
        vite = start_vite(npm, args.port)
        print(f"\n  Lookback UI (hot reload): http://localhost:{VITE_PORT}\n", flush=True)

    try:
        uvicorn.run(
            "app.main:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
            reload_dirs=[str(PACKAGE_DIR)] if args.reload else None,
        )
    finally:
        if vite is not None:
            stop_process_tree(vite)


def build(args: argparse.Namespace) -> None:
    npm = find_npm()
    try:
        npm_install(npm, force=args.install)
        subprocess.run([npm, "run", "build"], cwd=FRONTEND_DIR, check=True)
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    print(f"Frontend built into {FRONTEND_DIR / 'dist'}. Start it with: uv run app --no-frontend")


def main() -> None:
    parser = argparse.ArgumentParser(prog="app", description="Run Lookback locally.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-reload", dest="reload", action="store_false", help="disable auto-reload")
    parser.add_argument(
        "--no-frontend", dest="frontend", action="store_false", help="do not start the Vite dev server"
    )
    parser.set_defaults(func=serve)

    commands = parser.add_subparsers(title="commands", metavar="{build}")
    build_parser = commands.add_parser("build", help="build the frontend into frontend/dist")
    build_parser.add_argument(
        "--install", action="store_true", help="reinstall npm packages even if node_modules exists"
    )
    build_parser.set_defaults(func=build)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
