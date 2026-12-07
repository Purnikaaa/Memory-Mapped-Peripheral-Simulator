"""Launcher for the NEXUS 3D Memory-Mapped Peripheral & Interrupt Simulator."""

import os
import threading
import webbrowser

import uvicorn


def _open_browser(url: str) -> None:
    if os.environ.get("NO_BROWSER") != "1":
        webbrowser.open(url)


if __name__ == "__main__":
    host = "127.0.0.1"
    port = int(os.environ.get("PORT", "8000"))
    url = f"http://{host}:{port}"
    print(f"Starting NEXUS 3D MMIO Simulator at {url}")
    threading.Timer(1.0, _open_browser, args=(url,)).start()
    uvicorn.run("server:app", host=host, port=port, reload=False)
