"""Serves the built React app (frontend/dist).

Files are served from a list made at start-up, never by joining the request
path onto a directory, so no path traversal (including Windows UNC tricks).
"""
from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

# Windows' registry often lacks these, which would serve fonts and scripts as
# application/octet-stream (and nosniff then makes browsers refuse scripts).
for _type, _ext in (("font/woff2", ".woff2"), ("font/woff", ".woff"), ("text/javascript", ".js"),
                    ("text/css", ".css"), ("image/svg+xml", ".svg")):
    mimetypes.add_type(_type, _ext)

PLACEHOLDER = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>ZeroKlip</title>
</head><body><h1>ZeroKlip API is running</h1>
<p>The web app has not been built. Run <code>npm install</code> and <code>npm run build</code> in
<code>frontend/</code>, or use the Vite dev server (<code>npm run dev</code>).</p></body></html>"""


def _scan(dist: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not dist.is_dir():
        return files
    for path in dist.rglob("*"):
        if path.is_file():
            files["/" + path.relative_to(dist).as_posix()] = path
    return files


def mount_spa(app: FastAPI, dist: Path) -> None:
    files = _scan(dist)
    index = files.get("/index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str, request: Request) -> Response:
        path = "/" + full_path
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        target = files.get(path)
        if target is not None and path != "/index.html":
            media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            cache = "public, max-age=31536000, immutable" if path.startswith("/assets/") else "no-cache"
            return FileResponse(target, media_type=media_type, headers={"Cache-Control": cache})
        if index is None:
            return HTMLResponse(PLACEHOLDER)
        return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-cache"})
