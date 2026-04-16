"""
Fshare link resolver.

Flow:
- Input: any fshare URL, e.g.
    https://www.fshare.vn/file/OJCV3J6Y37IN?token=...
    https://www.fshare.vn/folder/JCUVNCH4SGLB

- For file URLs: extract code and call fspoint getlink, return a single stream.
- For folder URLs: fetch folder page, extract every /file/<code> link, then
  resolve each. Files are returned as "episodes" (even if the movie is really
  one file, CloudStream will just show one episode which is fine).

The fspoint service used:
    http://fspoint.shop:8305/getlink?id=<code>
    -> {"URL": "...", "Name": "..."}
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import httpx
from bs4 import BeautifulSoup

__all__ = [
    "DEFAULT_GETLINK",
    "FSHARE_FILE_RE",
    "FSHARE_FOLDER_RE",
    "StreamFile",
    "parse_fshare",
    "resolve_code",
    "list_folder",
    "resolve_url",
]

FSHARE_FILE_RE = re.compile(r"fshare\.vn/file/([A-Z0-9]+)", re.IGNORECASE)
FSHARE_FOLDER_RE = re.compile(r"fshare\.vn/folder/([A-Z0-9]+)", re.IGNORECASE)

DEFAULT_GETLINK = "http://fspoint.shop:8305/getlink"


@dataclass
class StreamFile:
    name: str
    code: str
    url: Optional[str] = None      # direct playable URL, once resolved
    error: Optional[str] = None


def parse_fshare(url: str) -> tuple[str, str] | None:
    """Return ('file'|'folder', code) or None."""
    m = FSHARE_FILE_RE.search(url)
    if m:
        return "file", m.group(1).upper()
    m = FSHARE_FOLDER_RE.search(url)
    if m:
        return "folder", m.group(1).upper()
    return None


async def resolve_code(
    client: httpx.AsyncClient,
    code: str,
    getlink_endpoint: str = DEFAULT_GETLINK,
) -> StreamFile:
    try:
        r = await client.get(getlink_endpoint, params={"id": code}, timeout=30.0)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        return StreamFile(name=code, code=code, error=f"getlink failed: {e}")

    name = data.get("Name") or data.get("name") or code
    direct = data.get("URL") or data.get("url") or data.get("link")
    if not direct:
        return StreamFile(name=name, code=code, error=f"no URL in response: {data}")
    return StreamFile(name=name, code=code, url=direct)


async def list_folder(
    client: httpx.AsyncClient,
    folder_code: str,
) -> list[StreamFile]:
    """
    Scrape the public folder page to list files inside.
    Fshare renders the folder listing server-side for public folders.
    """
    url = f"https://www.fshare.vn/folder/{folder_code}"
    r = await client.get(url, follow_redirects=True, timeout=30.0,
                         headers={"User-Agent": "Mozilla/5.0 SheetStream/1.0"})
    r.raise_for_status()
    html = r.text

    soup = BeautifulSoup(html, "html.parser")
    out: list[StreamFile] = []
    seen: set[str] = set()

    # Strategy 1: anchors pointing to /file/<code>
    for a in soup.select("a[href*='/file/']"):
        href = a.get("href") or ""
        m = FSHARE_FILE_RE.search(href)
        if not m:
            continue
        code = m.group(1).upper()
        if code in seen:
            continue
        seen.add(code)
        # Try to find a nice name near the anchor
        name = a.get("title") or a.get_text(strip=True) or code
        out.append(StreamFile(name=name, code=code))

    # Strategy 2: regex fallback from raw HTML (some pages use onclick handlers)
    if not out:
        for code in set(c.upper() for c in FSHARE_FILE_RE.findall(html)):
            out.append(StreamFile(name=code, code=code))

    # natural sort by name so "Tap 01, Tap 02, ..." stays correct
    out.sort(key=_natural_key)
    return out


_NUM_RE = re.compile(r"(\d+)")


def _natural_key(sf: StreamFile):
    parts = _NUM_RE.split(sf.name or sf.code)
    return [int(p) if p.isdigit() else p.lower() for p in parts]


async def resolve_url(
    client: httpx.AsyncClient,
    url: str,
    getlink_endpoint: str = DEFAULT_GETLINK,
    resolve_folder: bool = False,
) -> list[StreamFile]:
    """
    Given any fshare URL, return a list of StreamFile.
    - file URL -> 1 resolved item
    - folder URL -> 1 item PER FILE if resolve_folder=True (resolved),
                    else list of unresolved files (just names + codes)
    """
    parsed = parse_fshare(url)
    if not parsed:
        return [StreamFile(name=url, code="", error="not an fshare url")]

    kind, code = parsed
    if kind == "file":
        return [await resolve_code(client, code, getlink_endpoint)]

    files = await list_folder(client, code)
    if resolve_folder:
        resolved: list[StreamFile] = []
        for f in files:
            resolved.append(await resolve_code(client, f.code, getlink_endpoint))
        return resolved
    return files
