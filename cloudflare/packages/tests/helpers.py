"""Shared constants and helpers for the end-to-end tests."""

from __future__ import annotations

import datetime as dt
import email.utils
import http.client
import json
import subprocess
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from seed import ROOT, WRANGLER, content_for, fixture

DB_NAME = "packages-bucket-logs"
NOT_FOUND_HTML = (ROOT / "src" / "404.html").read_text()

ISO_KEY = "installer/v2026.2.1/Win64/WPILib_Windows-2026.2.1.iso"
ISO_PATH = "/" + ISO_KEY
ISO_SIZE = fixture(ISO_KEY).size
ISO_BYTES = content_for(ISO_KEY, ISO_SIZE)


def run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def url_path(key: str) -> str:
    return "/" + quote(key)


def resolve(base_path: str, href: str) -> str:
    return urlsplit(urljoin("http://x" + base_path, href)).path


def http_date(d: dt.datetime) -> str:
    return email.utils.format_datetime(d.astimezone(dt.timezone.utc), usegmt=True)


@dataclass
class Resp:
    status: int
    headers: dict[str, str]  # lower-cased names
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode()


@dataclass
class Row:
    name: str
    href: str
    modified: str
    size: str


class Listing(HTMLParser):
    """Parses a directory listing page into its title, heading and table rows."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.title = self.h1 = ""
        self.rows: list[Row] = []
        self._tag: str | None = None
        self._cells: list[str] | None = None
        self._href = ""
        self.feed(html)

    @property
    def names(self) -> list[str]:
        return [r.name for r in self.rows]

    def handle_starttag(self, tag, attrs):
        self._tag = tag
        if tag == "tr":
            self._cells = []
        elif tag == "td" and self._cells is not None:
            self._cells.append("")
        elif tag == "a":
            self._href = dict(attrs).get("href", "")

    def handle_endtag(self, tag):
        if tag == "tr" and self._cells:
            self.rows.append(Row(self._cells[0], self._href, self._cells[1], self._cells[2]))
            self._cells = None
        self._tag = None

    def handle_data(self, data):
        if self._tag == "title":
            self.title += data
        elif self._tag == "h1":
            self.h1 += data
        elif self._cells:
            self._cells[-1] += data


class Worker:
    """HTTP + D1 client for a running `wrangler dev` instance."""

    def __init__(self, port: int, persist: Path):
        self.port = port
        self.persist = persist

    def request(self, method: str, path: str, headers: dict[str, str] | None = None) -> Resp:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, headers=headers or {})
            r = conn.getresponse()
            return Resp(r.status, {k.lower(): v for k, v in r.getheaders()}, r.read())
        finally:
            conn.close()

    def get(self, path: str, **headers: str) -> Resp:
        """GET with headers as kwargs: if_none_match="..." -> If-None-Match."""
        return self.request("GET", path, {k.replace("_", "-"): v for k, v in headers.items()})

    def head(self, path: str) -> Resp:
        return self.request("HEAD", path)

    def listing(self, path: str) -> Listing:
        r = self.get(path)
        assert r.status == 200, f"{path}: {r.status}"
        return Listing(r.text)

    def d1(self, sql: str) -> list[dict]:
        out = run([WRANGLER, "d1", "execute", DB_NAME, "--local", "--persist-to", str(self.persist), "--json",
                   "--command", sql])
        return json.loads(out)[0]["results"]

    def clear_downloads(self) -> None:
        self.d1("DELETE FROM downloads")

    def downloads(self, expected: int, timeout: float = 10.0) -> list[dict]:
        """Rows are written via waitUntil, so poll until `expected` rows exist. When expecting 0,
        wait a short settle period so late writes are still caught."""
        deadline = time.time() + (2.0 if expected == 0 else timeout)
        while True:
            rows = self.d1("SELECT * FROM downloads ORDER BY id")
            if len(rows) >= max(expected, 1) or time.time() >= deadline:
                return rows
            time.sleep(0.3)
