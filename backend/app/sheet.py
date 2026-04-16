"""
Google Sheet loader.

Supports:
- Public sheets shared with "Anyone with the link".
- Multi-tab workbooks: auto-discovers every tab and merges their rows.
- Flexible column detection: the sheet can have any column order/names;
  we try to detect `title`, `link`, `poster`, `description`, `year`, `type`,
  `episode`, `season`, `genre` by header keywords (Vietnamese + English).
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from typing import Iterable

import httpx
from bs4 import BeautifulSoup

SHEET_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]+)")
GID_RE = re.compile(r"[?&#]gid=(\d+)")

CSV_EXPORT = "https://docs.google.com/spreadsheets/d/{id}/export?format=csv&gid={gid}"
HTML_VIEW = "https://docs.google.com/spreadsheets/d/{id}/htmlview"


def extract_sheet_id(sheet_url_or_id: str) -> str:
    """Accept either a full Sheets URL or the raw ID."""
    s = sheet_url_or_id.strip()
    m = SHEET_ID_RE.search(s)
    if m:
        return m.group(1)
    # plausibly already an ID
    if re.fullmatch(r"[a-zA-Z0-9-_]{20,}", s):
        return s
    raise ValueError(f"Cannot find spreadsheet id in: {sheet_url_or_id!r}")


@dataclass
class SheetTab:
    gid: str
    title: str


@dataclass
class MovieRow:
    id: str                         # stable hash id
    title: str
    link: str                       # source link (e.g. Fshare URL)
    original_title: str | None = None
    poster: str | None = None
    description: str | None = None
    year: int | None = None
    type: str = "movie"             # "movie" | "series"
    season: int | None = None
    episode: int | None = None
    genre: list[str] = field(default_factory=list)
    tab: str = ""                   # which tab/category it came from
    extras: dict = field(default_factory=dict)

    def dump(self) -> dict:
        d = asdict(self)
        return d


# -- helpers ---------------------------------------------------------------

def _strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _strip_accents(s or "").lower())


COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("title", "name", "ten", "tenphim", "tuade", "phim", "tieude"),
    "link": ("link", "url", "source", "fshare", "lien", "nguon", "duongdan"),
    "poster": ("poster", "image", "img", "thumb", "thumbnail", "anh", "hinh", "hinhanh", "cover"),
    "description": ("description", "desc", "overview", "plot", "pilot", "synopsis",
                    "noidung", "motat", "motatphim", "tomtat"),
    "year": ("year", "nam", "namphathanh", "releaseyear"),
    "type": ("type", "kind", "loai", "category", "theloai"),
    "season": ("season", "phan", "mua"),
    "episode": ("episode", "ep", "tap", "sotap"),
    "genre": ("genre", "genres", "category", "categories", "theloai", "tag", "tags"),
}


def _detect_columns(header: list[str]) -> dict[str, int]:
    """Map logical field -> column index.

    We prefer exact matches. A substring match is only allowed when the
    alias is clearly contained as a prefix/suffix surrounded by a separator
    (so `nam` does NOT match `name`, but `tenphim` still matches `phim`).
    """
    norm_headers = [_norm(h) for h in header]

    def _match(alias: str, nh: str) -> bool:
        if alias == nh:
            return True
        # substring match only if alias is at least 5 chars long
        # (avoids 2-3 char aliases accidentally matching inside other words)
        return len(alias) >= 5 and alias in nh

    resolved: dict[str, int] = {}
    # First pass: exact match
    for field_name, aliases in COLUMN_ALIASES.items():
        for idx, nh in enumerate(norm_headers):
            if nh and nh in aliases:
                resolved[field_name] = idx
                break
    # Second pass: loose match for still-unresolved fields
    for field_name, aliases in COLUMN_ALIASES.items():
        if field_name in resolved:
            continue
        for idx, nh in enumerate(norm_headers):
            if not nh:
                continue
            if any(_match(a, nh) for a in aliases):
                resolved[field_name] = idx
                break
    return resolved


_TITLE_YEAR_RE = re.compile(r"\((\d{4})\)")


def _parse_year(s: str) -> int | None:
    if not s:
        return None
    m = _TITLE_YEAR_RE.search(s)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            pass
    # try plain 4-digit
    m2 = re.search(r"\b(19|20)\d{2}\b", s)
    return int(m2.group(0)) if m2 else None


def _clean_title(s: str) -> tuple[str, str | None]:
    """Return (display_title, original_title_or_None).

    Sheets here use the pattern:  "Tên Việt - English Title - (2025) (extras)"
    We use the Vietnamese half as the display title and keep the English half
    as an alternative title for search.
    """
    s0 = re.sub(
        r"\s*[\(\{\[][^)\]\}]*"
        r"(?:sub|thuyet\s*minh|long\s*tieng|mux|phu\s*de|phim\s*viet|lo\s*gi|2160p|1080p|720p)"
        r"[^)\]\}]*[\)\]\}]",
        "",
        s,
        flags=re.IGNORECASE,
    )
    # strip trailing year parens too
    s0 = re.sub(r"\s*\(\s*\d{4}\s*\)\s*$", "", s0).strip(" -\t")

    parts = [p.strip(" -\t") for p in re.split(r"\s+-\s+", s0) if p.strip(" -\t")]
    if len(parts) >= 2:
        return parts[0], parts[1]
    return s0.strip(" -\t"), None


def _row_id(sheet_id: str, tab_title: str, title: str, link: str) -> str:
    import hashlib
    h = hashlib.sha1(f"{sheet_id}|{tab_title}|{title}|{link}".encode()).hexdigest()
    return h[:16]


# -- tab discovery ---------------------------------------------------------

_ITEMS_PUSH_RE = re.compile(
    r'items\.push\(\{\s*name:\s*"((?:\\.|[^"\\])*)"\s*,\s*pageUrl:[^,]*,\s*gid:\s*"(\d+)"',
    re.DOTALL,
)


def _unescape_js(s: str) -> str:
    """Minimal JS-string unescape for the bits Google emits."""
    return (
        s.replace(r"\/", "/")
         .replace(r"\x7b", "{")
         .replace(r"\x7d", "}")
         .replace(r"\x3d", "=")
         .replace(r"\x26", "&")
         .replace(r"\x22", '"')
         .replace(r"\"", '"')
         .replace(r"\n", " ")
         .replace(r"\\", "\\")
    )


async def list_tabs(client: httpx.AsyncClient, sheet_id: str) -> list[SheetTab]:
    """
    Discover all tabs from the public `htmlview` page.

    Google renders the tab bar as a JS block with repeated calls:
      items.push({name: "...", pageUrl: "...", gid: "1234"});
    which is both stable across UI refreshes and easy to regex out.
    """
    url = HTML_VIEW.format(id=sheet_id)
    r = await client.get(url, follow_redirects=True, timeout=20.0)
    r.raise_for_status()
    html = r.text

    tabs: list[SheetTab] = []
    seen: set[str] = set()
    for m in _ITEMS_PUSH_RE.finditer(html):
        name = _unescape_js(m.group(1)).strip()
        gid = m.group(2)
        if gid in seen:
            continue
        seen.add(gid)
        tabs.append(SheetTab(gid=gid, title=name or f"Sheet-{gid}"))

    if tabs:
        return tabs

    # Fallback 1: look for bare sheet-button ids (older markup).
    soup = BeautifulSoup(html, "html.parser")
    for li in soup.select("li[id^='sheet-button-']"):
        sid = li.get("id", "")
        gid = sid.rsplit("-", 1)[-1]
        if gid in seen:
            continue
        seen.add(gid)
        title = (li.find("a") or li).get_text(strip=True) or f"Sheet-{gid}"
        tabs.append(SheetTab(gid=gid, title=title))

    # Fallback 2: at least the first sheet.
    if not tabs:
        tabs.append(SheetTab(gid="0", title="Sheet1"))
    return tabs


# -- CSV parsing -----------------------------------------------------------

async def fetch_tab_csv(client: httpx.AsyncClient, sheet_id: str, gid: str) -> str:
    url = CSV_EXPORT.format(id=sheet_id, gid=gid)
    r = await client.get(url, follow_redirects=True, timeout=30.0)
    r.raise_for_status()
    return r.text


def parse_tab_rows(csv_text: str, sheet_id: str, tab: SheetTab) -> list[MovieRow]:
    rdr = csv.reader(io.StringIO(csv_text))
    rows = [r for r in rdr if any(cell.strip() for cell in r)]
    if not rows:
        return []

    # Find header row: the first row that contains a "link/url/fshare" cell
    header_idx = 0
    for i, row in enumerate(rows[:20]):
        norm = [_norm(c) for c in row]
        if any(a in norm for a in COLUMN_ALIASES["link"]):
            header_idx = i
            break

    header = rows[header_idx]
    col_map = _detect_columns(header)

    # If no link column at all, assume: title=0, link=1, poster=2, description=3
    if "link" not in col_map:
        col_map = {"title": 0, "link": 1, "poster": 2, "description": 3}
        header_idx = -1  # no header row; treat all rows as data

    link_idx = col_map["link"]
    title_idx = col_map.get("title")
    poster_idx = col_map.get("poster")
    desc_idx = col_map.get("description")
    year_idx = col_map.get("year")
    type_idx = col_map.get("type")
    genre_idx = col_map.get("genre")
    season_idx = col_map.get("season")
    episode_idx = col_map.get("episode")

    out: list[MovieRow] = []
    for r in rows[header_idx + 1 :] if header_idx >= 0 else rows:
        def g(i):
            return r[i].strip() if i is not None and i < len(r) else ""

        link = g(link_idx)
        if not link or not link.startswith(("http://", "https://")):
            continue
        # We currently only resolve Fshare. Skip rows pointing elsewhere
        # (e.g. 4share links, banner rows) so the catalog stays clean.
        if "fshare.vn/" not in link:
            continue

        raw_title = g(title_idx) if title_idx is not None else ""
        title, original_title = _clean_title(raw_title)
        if not title:
            title = link.rsplit("/", 1)[-1]

        poster = g(poster_idx) or None
        description = g(desc_idx) or None

        # Year
        year_val = None
        if year_idx is not None:
            try:
                year_val = int(re.sub(r"\D", "", g(year_idx)) or 0) or None
            except ValueError:
                year_val = None
        if not year_val:
            year_val = _parse_year(raw_title)

        # Type
        t_type = (g(type_idx) or "").lower()
        is_series = False
        if t_type:
            is_series = any(k in t_type for k in ("series", "bo", "tv", "phim bo", "anime"))
        # folder fshare -> may be series OR multi-quality movie; we classify later by folder contents
        if "fshare.vn/folder/" in link:
            is_series = True  # treated as container; plugin will still show single episode if 1 file

        # Genre
        genres: list[str] = []
        if genre_idx is not None:
            raw = g(genre_idx)
            if raw:
                genres = [x.strip() for x in re.split(r"[,/|;]", raw) if x.strip()]

        # Season / episode
        season_v = None
        episode_v = None
        try:
            season_v = int(g(season_idx)) if season_idx is not None and g(season_idx) else None
        except ValueError:
            season_v = None
        try:
            episode_v = int(g(episode_idx)) if episode_idx is not None and g(episode_idx) else None
        except ValueError:
            episode_v = None

        out.append(
            MovieRow(
                id=_row_id(sheet_id, tab.title, title, link),
                title=title,
                original_title=original_title,
                link=link,
                poster=poster or None,
                description=description,
                year=year_val,
                type="series" if is_series else "movie",
                season=season_v,
                episode=episode_v,
                genre=genres,
                tab=tab.title,
            )
        )
    return out


# -- public API ------------------------------------------------------------

async def load_sheet(
    client: httpx.AsyncClient,
    sheet_url_or_id: str,
    only_gid: str | None = None,
) -> tuple[list[SheetTab], list[MovieRow]]:
    sheet_id = extract_sheet_id(sheet_url_or_id)
    tabs = await list_tabs(client, sheet_id)
    if only_gid:
        tabs = [t for t in tabs if t.gid == only_gid]
    all_rows: list[MovieRow] = []
    for t in tabs:
        try:
            csv_text = await fetch_tab_csv(client, sheet_id, t.gid)
            all_rows.extend(parse_tab_rows(csv_text, sheet_id, t))
        except Exception as e:
            # skip broken tabs, keep going
            print(f"[sheet] tab {t.title}({t.gid}) failed: {e}")
    return tabs, all_rows
