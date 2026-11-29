"""Directory listings."""

import email.utils

import pytest

from helpers import ISO_PATH, NOT_FOUND_HTML, resolve
from seed import PAGINATION_COUNT, PAGINATION_DIR, content_for, fixture


def test_root(worker):
    page = worker.listing("/")
    assert page.title == page.h1 == "Index of /"
    assert page.names == ["game-tools/", "installer/", "many/", "misc/"]
    for row in page.rows:
        assert (row.href, row.modified, row.size) == (row.name, "-", "-")


def test_headers(worker):
    r = worker.get("/installer/")
    assert r.headers["content-type"] == "text/html"
    assert r.headers["cache-control"] == "no-store"


def test_subdirectory_has_parent_link(worker):
    page = worker.listing("/installer/")
    assert page.title == page.h1 == "Index of installer/"
    assert (page.rows[0].name, page.rows[0].href, page.rows[0].modified, page.rows[0].size) == ("../", "../", "-", "-")
    assert page.names[1:] == ["v2026.2.1/", "v2027.0.0-alpha-8/"]


def test_directories_before_files_sorted(worker):
    names = worker.listing("/misc/").names[1:]
    dirs = [n for n in names if n.endswith("/")]
    files = [n for n in names if not n.endswith("/")]
    assert names == dirs + files
    assert dirs == ["marker/", "sizes/"]
    assert files == sorted(files)


def test_file_row(worker):
    row = worker.listing("/installer/v2026.2.1/Win64/").rows[1]
    assert (row.name, row.href) == ("WPILib_Windows-2026.2.1.iso", "WPILib_Windows-2026.2.1.iso")
    assert row.size == "2.5 MB"
    last_modified = email.utils.parsedate_to_datetime(worker.head(ISO_PATH).headers["last-modified"])
    assert row.modified == last_modified.strftime("%Y-%m-%d %H:%MZ")


@pytest.mark.parametrize(
    "path, name, size",
    [
        ("/misc/sizes/", "999-bytes.bin", "999 B"),
        ("/misc/sizes/", "1000-bytes.bin", "1.0 kB"),
        ("/misc/sizes/", "1234567-bytes.bin", "1.2 MB"),
        ("/misc/", "empty.bin", "0 B"),
        ("/game-tools/", "readme with spaces.txt", "512 B"),
        ("/installer/v2027.0.0-alpha-8/Win64/", "WPILib_Windows-2027.0.0-alpha-8.iso", "3.0 MB"),
    ],
)
def test_size_formatting(worker, path, name, size):
    sizes = {r.name: r.size for r in worker.listing(path).rows}
    assert sizes[name] == size


@pytest.mark.parametrize("key", ["misc/<b>&\"quote'.txt", "misc/ünïcödé file.txt", "misc/100%.txt"])
def test_special_characters_escaped_and_linked(worker, key):
    r = worker.get("/misc/")
    assert "<b>" not in r.text
    page = worker.listing("/misc/")
    hrefs = {row.name: row.href for row in page.rows}
    name = key.removeprefix("misc/")
    assert name in hrefs
    d = worker.get(resolve("/misc/", hrefs[name]))
    assert d.status == 200
    assert d.body == content_for(key, fixture(key).size)


@pytest.mark.parametrize(
    "path", ["/", "/installer/", "/installer/v2026.2.1/", "/game-tools/", "/misc/", "/misc/marker/"]
)
def test_every_link_resolves(worker, path):
    for row in worker.listing(path).rows:
        target = resolve(path, row.href)
        assert worker.head(target).status == 200, target


def test_folder_marker_object_hidden(worker):
    assert worker.listing("/misc/marker/").names == ["../", "inside.txt"]


def test_pagination_lists_everything(worker):
    files = worker.listing("/" + PAGINATION_DIR).names[1:]
    assert files == [f"file-{i:04d}.txt" for i in range(PAGINATION_COUNT)]


def test_head(worker):
    r = worker.head("/installer/")
    assert (r.status, r.body) == (200, b"")


@pytest.mark.parametrize(
    "path", ["/nope/", "/installer/v1999/", "/installer/v2026.2.1/Win64/WPILib_Windows-2026.2.1.iso/"]
)
def test_missing_directory_404(worker, path):
    r = worker.get(path)
    assert r.status == 404
    assert r.text == NOT_FOUND_HTML


@pytest.mark.parametrize("path", ["/installer", "/installer/v2026.2.1", "/misc/marker", "/many"])
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_directory_without_slash_redirects(worker, path, method):
    r = worker.request(method, path)
    assert r.status == 301
    assert resolve("/", r.headers["location"]) == path + "/"


def test_directory_redirect_ignores_range(worker):
    assert worker.get("/installer", range="bytes=0-1").status == 301
