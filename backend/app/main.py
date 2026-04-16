"""
SheetStream backend: turn any public Google Sheet of Fshare links into a
browseable movie catalog for the CloudStream Android app.

Endpoints (all JSON):
  GET  /healthz
  GET  /tabs?sheet=<url|id>
  GET  /catalog?sheet=<url|id>&tab=<gid?>&q=<query?>&limit=100&offset=0
  GET  /movie?sheet=<url|id>&id=<row_id>
       -> metadata + unresolved episode list (fast)
  GET  /episodes?sheet=<url|id>&id=<row_id>
       -> resolves all fshare files inside and returns direct URLs
  GET  /resolve?code=<FSHARE_CODE>
       -> resolve a single fshare file code to direct URL

The results are cached in memory (TTL) to keep Google Sheets + Fshare happy.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx
from cachetools import TTLCache
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from . import fshare_native
from .fshare import DEFAULT_GETLINK, list_folder, parse_fshare, resolve_code
from .sheet import MovieRow, extract_sheet_id, load_sheet

SHEET_TTL = int(os.getenv("SHEET_TTL", "600"))         # 10 minutes
FOLDER_TTL = int(os.getenv("FOLDER_TTL", "1800"))      # 30 minutes
STREAM_TTL = int(os.getenv("STREAM_TTL", "1800"))      # 30 minutes
GETLINK_URL = os.getenv("FSHARE_GETLINK", DEFAULT_GETLINK)

app = FastAPI(
    title="SheetStream",
    version="1.0.0",
    description="Google-Sheet -> CloudStream bridge with Fshare resolver.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

_sheet_cache: TTLCache = TTLCache(maxsize=64, ttl=SHEET_TTL)
_folder_cache: TTLCache = TTLCache(maxsize=256, ttl=FOLDER_TTL)
_stream_cache: TTLCache = TTLCache(maxsize=1024, ttl=STREAM_TTL)

_client: httpx.AsyncClient | None = None


@app.on_event("startup")
async def _startup() -> None:
    global _client
    _client = httpx.AsyncClient(
        headers={"User-Agent": "SheetStream/1.0 (+https://github.com/)"},
        timeout=30.0,
    )


@app.on_event("shutdown")
async def _shutdown() -> None:
    if _client is not None:
        await _client.aclose()


def client() -> httpx.AsyncClient:
    assert _client is not None, "http client not ready"
    return _client


async def _load(sheet: str) -> tuple[list[dict], list[MovieRow]]:
    key = extract_sheet_id(sheet)
    if key in _sheet_cache:
        return _sheet_cache[key]
    tabs, rows = await load_sheet(client(), sheet)
    payload = ([{"gid": t.gid, "title": t.title} for t in tabs], rows)
    _sheet_cache[key] = payload
    return payload


# ---------------------------------------------------------------------------


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "sheetstream",
        "resolver": "native" if fshare_native.enabled() else "fspoint",
        "fshare_endpoint": GETLINK_URL if not fshare_native.enabled() else None,
    }


@app.get("/tabs")
async def get_tabs(sheet: str = Query(..., description="Sheet URL or ID")) -> dict[str, Any]:
    tabs, _ = await _load(sheet)
    return {"sheet_id": extract_sheet_id(sheet), "tabs": tabs}


@app.get("/catalog")
async def get_catalog(
    sheet: str = Query(...),
    tab: str | None = Query(None, description="Optional gid to filter"),
    q: str | None = Query(None, description="Search query (title contains)"),
    limit: int = Query(200, ge=1, le=2000),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    tabs, rows = await _load(sheet)
    if tab:
        tab_title = next((t["title"] for t in tabs if t["gid"] == tab), None)
        if tab_title is not None:
            rows = [r for r in rows if r.tab == tab_title]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r.title.lower()]
    total = len(rows)
    sliced = rows[offset : offset + limit]
    return {
        "total": total,
        "count": len(sliced),
        "offset": offset,
        "limit": limit,
        "tabs": tabs,
        "items": [r.dump() for r in sliced],
    }


@app.get("/movie")
async def get_movie(
    sheet: str = Query(...),
    id: str = Query(..., description="row id from /catalog"),
) -> dict[str, Any]:
    _, rows = await _load(sheet)
    row = next((r for r in rows if r.id == id), None)
    if not row:
        raise HTTPException(404, "movie not found")

    # Preview the files inside without resolving (fast)
    files: list[dict] = []
    parsed = parse_fshare(row.link)
    if parsed and parsed[0] == "folder":
        folder_code = parsed[1]
        files = await _list_folder_cached(folder_code)
    elif parsed and parsed[0] == "file":
        files = [{"code": parsed[1], "name": row.title}]

    data = row.dump()
    data["files"] = files
    return data


async def _list_folder_cached(folder_code: str) -> list[dict]:
    cached = _folder_cache.get(folder_code)
    if cached is not None:
        return cached
    if fshare_native.enabled():
        items = await fshare_native.list_folder(folder_code)
    else:
        stream_files = await list_folder(client(), folder_code)
        items = [{"code": f.code, "name": f.name} for f in stream_files]
    _folder_cache[folder_code] = items
    return items


async def _resolve_cached(code: str) -> dict:
    cached = _stream_cache.get(code)
    if cached:
        return cached
    if fshare_native.enabled():
        payload = await fshare_native.resolve_file(code)
    else:
        sf = await resolve_code(client(), code.upper(), GETLINK_URL)
        payload = {"url": sf.url, "filename": sf.name, "error": sf.error}
    _stream_cache[code] = payload
    return payload


@app.get("/episodes")
async def get_episodes(
    sheet: str = Query(...),
    id: str = Query(...),
) -> dict[str, Any]:
    """Resolve ALL files inside a folder (or the single file) and return direct URLs."""
    _, rows = await _load(sheet)
    row = next((r for r in rows if r.id == id), None)
    if not row:
        raise HTTPException(404, "movie not found")

    parsed = parse_fshare(row.link)
    if not parsed:
        raise HTTPException(400, f"unsupported link: {row.link}")

    # Use the same caches as /movie so we don't hit Fshare twice.
    if parsed[0] == "folder":
        file_dicts = await _list_folder_cached(parsed[1])
    else:
        file_dicts = [{"code": parsed[1], "name": row.title}]

    sem = asyncio.Semaphore(4)

    async def _r(code: str, name: str):
        async with sem:
            payload = await _resolve_cached(code)
        return {"code": code, "name": name, **payload}

    results = await asyncio.gather(*[_r(f["code"], f["name"]) for f in file_dicts])
    return {"id": row.id, "title": row.title, "episodes": results}


@app.get("/resolve")
async def resolve_one(code: str = Query(..., min_length=4)) -> dict[str, Any]:
    payload = await _resolve_cached(code.upper())
    return {"code": code.upper(), **payload}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=True)
