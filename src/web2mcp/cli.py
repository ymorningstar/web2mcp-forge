from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .discover import discover
from .generate import export_bundle

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="web2mcp", description="Authorized web surfaces → OpenAPI + FastMCP.")
    parser.add_argument("--version", action="version", version="web2mcp 0.1.0")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve"); serve.add_argument("--host", default="127.0.0.1"); serve.add_argument("--port", type=int, default=8090)
    export = sub.add_parser("export"); export.add_argument("url"); export.add_argument("--out", default="bundle"); export.add_argument("--json", action="store_true")
    discover_parser = sub.add_parser("discover"); discover_parser.add_argument("url"); discover_parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "serve":
        import uvicorn
        from .app import create_app
        uvicorn.run(create_app(), host=args.host, port=args.port)
        return 0
    if args.command == "export":
        result = discover(args.url)
        info = export_bundle(result, args.out)
        print(json.dumps(info, indent=2))
        return 0
    result = discover(args.url)
    print(json.dumps({"title": result.title, "mode": result.mode, "status": result.status, "endpoints": [e.name for e in result.endpoints]}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
