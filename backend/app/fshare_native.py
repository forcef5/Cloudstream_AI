"""
Native Fshare resolver: thin async wrapper around the sync `fshare_api3.FshareAPI`
client the user brought in. This lets SheetStream log in to Fshare with a real
account and pull direct download URLs without relying on third-party proxies
(fspoint.shop etc).

Enable by exporting `FSHARE_EMAIL` and `FSHARE_PASSWORD` before starting the
backend. `main.py` picks native mode automatically when both are set.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import os
import sys
import threading
from dataclasses import dataclass
from typing import Any

# The legacy module prints noisy progress lines; we redirect stdout while
# calling into it to keep our server logs clean.
from .fshare_api3 import FshareAPI

_LOCK = threading.Lock()


@dataclass
class _Session:
    api: FshareAPI
    ok: bool


_session: _Session | None = None


def _ensure_session(email: str, password: str) -> _Session:
    global _session
    if _session is not None and _session.ok:
        return _session
    api = FshareAPI(email=email, password=password)
    # Swallow the prints inside login().
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        res = api.login()
    _session = _Session(api=api, ok=res.get("status") == "success")
    if not _session.ok:
        raise RuntimeError(f"Fshare login failed: {res.get('message') or res}")
    return _session


def _sync_resolve(fshare_url: str) -> dict[str, Any]:
    email = os.environ.get("FSHARE_EMAIL", "").strip()
    password = os.environ.get("FSHARE_PASSWORD", "").strip()
    if not email or not password:
        raise RuntimeError("FSHARE_EMAIL / FSHARE_PASSWORD not set")

    with _LOCK:
        s = _ensure_session(email, password)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            res = s.api.get_download_link(fshare_url)
        if res.get("status") != "success":
            # On auth errors, force a re-login next call.
            global _session
            _session = None
        return res


def _sync_list_folder(folder_url: str) -> list[dict[str, Any]]:
    email = os.environ.get("FSHARE_EMAIL", "").strip()
    password = os.environ.get("FSHARE_PASSWORD", "").strip()
    if not email or not password:
        raise RuntimeError("FSHARE_EMAIL / FSHARE_PASSWORD not set")

    with _LOCK:
        s = _ensure_session(email, password)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            res = s.api.get_all_files_from_folder(folder_url, recursive=True)
        if res.get("status") != "success":
            return []
        return res.get("files", []) or []


def enabled() -> bool:
    return bool(os.environ.get("FSHARE_EMAIL") and os.environ.get("FSHARE_PASSWORD"))


async def resolve_file(code: str) -> dict[str, Any]:
    """Async: resolve a Fshare file code to a direct URL via official API."""
    url = f"https://www.fshare.vn/file/{code}"
    res = await asyncio.to_thread(_sync_resolve, url)
    return {
        "url": res.get("download_url") if res.get("status") == "success" else None,
        "filename": None,  # Fshare download API doesn't return the filename
        "error": None if res.get("status") == "success" else res.get("message"),
    }


async def list_folder(code: str) -> list[dict[str, Any]]:
    """Async: list files inside a Fshare folder via official API.

    Returns a list of {"code", "name"} items sorted naturally by name.
    """
    url = f"https://www.fshare.vn/folder/{code}"
    raw = await asyncio.to_thread(_sync_list_folder, url)
    items: list[dict[str, Any]] = []
    for it in raw:
        linkcode = it.get("linkcode") or ""
        if not linkcode:
            continue
        items.append({"code": linkcode, "name": it.get("name") or linkcode})
    import re as _re

    def _key(x: dict[str, Any]):
        return [int(p) if p.isdigit() else p.lower()
                for p in _re.split(r"(\d+)", x["name"])]

    items.sort(key=_key)
    return items
