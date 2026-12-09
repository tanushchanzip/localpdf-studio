"""Desktop, web, and MCP launcher for LocalPDF Studio."""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

APP_TITLE = "LocalPDF Studio"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
BASE_DIR = Path(__file__).resolve().parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

logger = logging.getLogger("localpdf.launcher")


def _app_data_dir() -> Path:
    """Return a writable per-user LocalPDF data directory."""
    root = os.environ.get("LOCALAPPDATA")
    base = Path(root) if root else Path.home()
    data_dir = base / "LocalPDF"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def _ensure_stdio_streams() -> None:
    """Prevent crashes under pythonw.exe where sys.stdout/sys.stderr are None."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    try:
        log_path = _app_data_dir() / "localpdf.log"
        stream = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")

    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _is_port_free(host: str, port: int) -> bool:
    """Return True if host:port is not actively bound or accepting connections."""
    try:
        with socket.create_connection((host, port), timeout=0.15):
            return False
    except OSError:
        pass

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        exclusive_opt = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive_opt is not None:
            sock.setsockopt(socket.SOL_SOCKET, exclusive_opt, 1)
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def find_available_port(host: str = DEFAULT_HOST, preferred_port: int = DEFAULT_PORT) -> int:
    """Return preferred_port if free, otherwise fall back to a nearby or ephemeral free port."""
    for candidate in range(preferred_port, min(preferred_port + 26, 65535)):
        if _is_port_free(host, candidate):
            return candidate

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _fetch_json(url: str, timeout: float = 1.5) -> dict[str, Any]:
    """Fetch and decode a JSON response from a local HTTP endpoint."""
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        if resp.status != 200:
            raise RuntimeError(f"Unexpected HTTP {resp.status} from {url}")
        return json.loads(resp.read().decode("utf-8"))


class BackgroundUvicornServer:
    """Manage the FastAPI/Uvicorn backend on a background daemon thread."""

    def __init__(self, host: str, port: int, log_level: str = "warning") -> None:
        import uvicorn

        use_colors = bool(sys.stderr and hasattr(sys.stderr, "isatty") and sys.stderr.isatty())
        self.host = host
        self.port = port
        self.config = uvicorn.Config(
            "app.main:app",
            host=host,
            port=port,
            log_level=log_level,
            access_log=False,
            use_colors=use_colors,
        )
        self.server = uvicorn.Server(self.config)
        self.server.install_signal_handlers = lambda: None
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, name="localpdf-uvicorn", daemon=True)

    def _run(self) -> None:
        try:
            self.server.run()
        except BaseException as exc:  # pragma: no cover - surfaced in wait_for_health
            self.error = exc

    def start(self) -> None:
        """Start the Uvicorn server thread."""
        self.thread.start()

    def wait_for_health(self, timeout: float = 30.0) -> dict[str, Any]:
        """Poll /api/health until the server responds OK or fails."""
        health_url = f"http://{self.host}:{self.port}/api/health"
        deadline = time.monotonic() + timeout
        last_exc: Exception | None = None

        while time.monotonic() < deadline:
            if self.error is not None:
                raise RuntimeError(f"Backend failed to start: {self.error}") from self.error
            if not self.thread.is_alive() and not self.server.should_exit:
                raise RuntimeError("Backend server thread exited unexpectedly before becoming healthy.")

            try:
                data = _fetch_json(health_url, timeout=1.0)
                if data.get("status") == "ok":
                    return data
            except (urllib.error.URLError, OSError, ValueError, RuntimeError) as exc:
                last_exc = exc

            time.sleep(0.1)

        raise TimeoutError(f"Timed out waiting for {health_url} ({last_exc})")

    def stop(self, timeout: float = 3.0) -> None:
        """Gracefully shut down the Uvicorn server thread."""
        self.server.should_exit = True
        if self.thread.is_alive():
            self.thread.join(timeout=timeout)


def _start_backend(host: str, preferred_port: int, log_level: str) -> tuple[BackgroundUvicornServer, dict[str, Any]]:
    """Start the backend on preferred_port (or fallback free port) and wait for /api/health."""
    last_error: Exception | None = None
    attempted: set[int] = set()

    for attempt in range(3):
        port = find_available_port(host, preferred_port if attempt == 0 else preferred_port + attempt)
        if port in attempted:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind((host, 0))
                port = int(sock.getsockname()[1])
        attempted.add(port)

        if port != preferred_port:
            logger.info("Port %d busy; using free local port %d.", preferred_port, port)

        server = BackgroundUvicornServer(host=host, port=port, log_level=log_level)
        server.start()
        try:
            health = server.wait_for_health()
            return server, health
        except Exception as exc:
            last_error = exc
            server.stop(timeout=1.0)

    raise RuntimeError(f"Could not start LocalPDF backend: {last_error}")


def _is_webview2_available() -> bool:
    """Check whether Edge WebView2 runtime is available on Windows."""
    if sys.platform != "win32":
        return True
    try:
        from webview.platforms import winforms

        return bool(winforms._is_chromium())
    except Exception:
        return False


def _launch_pywebview(url: str, debug: bool = False) -> None:
    """Open the native pywebview desktop window backed by Edge WebView2."""
    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

    storage_dir = _app_data_dir() / "WebView2"
    storage_dir.mkdir(parents=True, exist_ok=True)

    webview.create_window(
        title=APP_TITLE,
        url=url,
        width=1360,
        height=860,
        min_size=(960, 620),
        background_color="#0d1117",
        text_select=True,
        zoomable=True,
    )
    gui_backend = "edgechromium" if sys.platform == "win32" else None
    webview.start(
        gui=gui_backend,
        debug=debug,
        private_mode=False,
        storage_path=str(storage_dir),
    )


def _find_app_browser() -> tuple[str, Path] | None:
    """Locate Microsoft Edge or Google Chrome executable for --app=URL fallback."""
    candidates = [
        ("edge", "msedge.exe", [r"Microsoft\Edge\Application\msedge.exe"]),
        ("chrome", "chrome.exe", [r"Google\Chrome\Application\chrome.exe"]),
    ]
    roots = [
        os.environ.get("PROGRAMFILES", ""),
        os.environ.get("PROGRAMFILES(X86)", ""),
        os.environ.get("LOCALAPPDATA", ""),
    ]

    for kind, exe_name, rel_paths in candidates:
        which_hit = shutil.which(exe_name) or shutil.which(Path(exe_name).stem)
        if which_hit and Path(which_hit).is_file():
            return kind, Path(which_hit)

        if sys.platform == "win32":
            import winreg

            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
                try:
                    with winreg.OpenKey(hive, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, None)
                        if val and Path(val).is_file():
                            return kind, Path(val)
                except OSError:
                    pass

        for root in roots:
            if not root:
                continue
            for rel in rel_paths:
                probe = Path(root) / rel
                if probe.is_file():
                    return kind, probe

    return None


def _wait_until_interrupted(server: BackgroundUvicornServer, url: str) -> None:
    """Keep the background server alive until Ctrl+C or server exit."""
    print(f"{APP_TITLE} is running at {url}. Press Ctrl+C to stop.", flush=True)
    try:
        while server.thread.is_alive() and not server.server.should_exit:
            time.sleep(0.4)
    except KeyboardInterrupt:
        pass


def _launch_browser_fallback(url: str, server: BackgroundUvicornServer, prefer_app_window: bool = True) -> None:
    """Launch Edge/Chrome --app=URL or the default system browser."""
    if prefer_app_window:
        browser = _find_app_browser()
        if browser is not None:
            kind, exe_path = browser
            profile_dir = _app_data_dir() / f"{kind}-app-profile"
            profile_dir.mkdir(parents=True, exist_ok=True)
            cmd = [
                str(exe_path),
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
            ]
            logger.info("Launching %s app window: %s", kind, exe_path)
            started = time.monotonic()
            proc = subprocess.Popen(cmd)
            try:
                exit_code = proc.wait()
                # If an existing browser instance immediately absorbed the window, keep server alive until Ctrl+C.
                if exit_code == 0 and (time.monotonic() - started) < 2.0:
                    _wait_until_interrupted(server, url)
                return
            except KeyboardInterrupt:
                return

    webbrowser.open(url)
    _wait_until_interrupted(server, url)


def _run_mcp_stdio() -> int:
    """Run the LocalPDF MCP server over stdio (must keep stdout clean)."""
    try:
        from app.mcp_server import main as mcp_main
    except ImportError as exc:
        print(f"Error: LocalPDF MCP server module (app.mcp_server) is unavailable: {exc}", file=sys.stderr)
        return 1

    mcp_main()
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="Launch LocalPDF Studio (native Windows desktop window, web browser, or stdio MCP server).",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Open LocalPDF Studio in the default web browser instead of the native desktop window.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Preferred local port (default: {DEFAULT_PORT}; automatically falls back if busy).",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Bind host (default: {DEFAULT_HOST}).",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run the LocalPDF MCP server over stdio instead of starting the desktop/web UI.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Start the local server, verify /api/health and /api/system-info, shut down cleanly, and exit.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging and WebView2 developer tools.",
    )
    parser.add_argument(
        "--console",
        action="store_true",
        help="Keep console output enabled (handled by start.bat).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    if args.mcp:
        return _run_mcp_stdio()

    _ensure_stdio_streams()
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if not (1 <= args.port <= 65535):
        print(f"Error: --port must be between 1 and 65535 (got {args.port})", file=sys.stderr)
        return 2

    os.chdir(BASE_DIR)
    uvicorn_level = "info" if (args.debug or args.web or args.console) else "warning"
    server, health = _start_backend(host=args.host, preferred_port=args.port, log_level=uvicorn_level)
    url = f"http://{server.host}:{server.port}"

    try:
        if args.check:
            sys_info = _fetch_json(f"{url}/api/system-info", timeout=5.0)
            payload = {
                "url": url,
                "port": server.port,
                "health": health,
                "system_info": sys_info,
                "webview2_available": _is_webview2_available(),
            }
            print(json.dumps(payload, indent=2), flush=True)
            return 0

        if args.web:
            _launch_browser_fallback(url, server, prefer_app_window=False)
            return 0

        if _is_webview2_available():
            try:
                _launch_pywebview(url, debug=args.debug)
                return 0
            except Exception as exc:
                logger.warning("Native WebView2 window failed (%s); falling back to browser app mode.", exc)

        else:
            logger.warning("Microsoft Edge WebView2 runtime not detected; falling back to browser app mode.")

        _launch_browser_fallback(url, server, prefer_app_window=True)
        return 0
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(main())
