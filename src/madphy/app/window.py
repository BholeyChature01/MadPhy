"""Open the app: a pywebview window if installed (``madphy[app]``), else the default browser."""

from __future__ import annotations

import contextlib
import importlib.util
import threading
import webbrowser
from pathlib import Path

from madphy.app.api import AppApi
from madphy.app.server import start_server

__all__ = ["main"]


def main(spec: Path | None = None, runs_dir: Path = Path("runs"), *, browser: bool = False) -> None:
    api = AppApi(runs_dir)
    if spec is not None:
        api.open_spec(str(spec))
    server, url, _ = start_server(api)
    try:
        if browser or importlib.util.find_spec("webview") is None:
            print(f"MadPhy app at {url}  (Ctrl+C to quit)")
            webbrowser.open(url)
            with contextlib.suppress(KeyboardInterrupt):
                threading.Event().wait()
            return
        import webview

        window = webview.create_window(
            "MadPhy",
            url,
            width=1480,
            height=920,
            min_size=(1100, 700),
            background_color="#0b0b0b",
            text_select=True,
        )
        assert window is not None

        def pick() -> str | None:
            files = window.create_file_dialog(
                webview.FileDialog.OPEN, file_types=("Spec JSON (*.json)", "All files (*.*)")
            )
            return str(files[0]) if files else None

        api.pick_file = pick
        webview.start()
    finally:
        api.stop()
        server.shutdown()
