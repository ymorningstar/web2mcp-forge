"""Windows desktop launcher for web2mcp-forge Schema Studio."""
from __future__ import annotations
import os, socket, sys, threading, time, webbrowser
from pathlib import Path

def resource(name: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / name

def main() -> int:
    data = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Web2MCP"
    if "--smoke" in sys.argv:
        import tempfile
        data = Path(tempfile.mkdtemp(prefix="web2mcp-smoke-"))
    data.mkdir(parents=True, exist_ok=True)
    os.environ["WEB2MCP_EXPORTS"] = str(data / "exports")
    os.environ.setdefault("WEB2MCP_UI", str(resource("ui")))
    import uvicorn
    from web2mcp.app import create_app
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); port = int(sock.getsockname()[1])
    app = create_app(os.environ["WEB2MCP_UI"])
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True); thread.start()
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2): break
        except OSError: time.sleep(0.05)
    if "--smoke" in sys.argv:
        server.should_exit = True; thread.join(timeout=5); return 0
    import tkinter as tk
    root = tk.Tk(); root.title("web2mcp-forge"); root.geometry("440x210"); root.resizable(False, False)
    url = f"http://127.0.0.1:{port}"
    tk.Label(root, text="web2mcp forge", font=("Georgia", 22)).pack(pady=(24, 4))
    tk.Label(root, text="Schema Studio is running locally.\nAuthorized surfaces only — no CAPTCHA bypass.").pack()
    tk.Button(root, text="Open Schema Studio", command=lambda: webbrowser.open(url)).pack(pady=18)
    root.mainloop(); server.should_exit = True; return 0

if __name__ == "__main__":
    raise SystemExit(main())
