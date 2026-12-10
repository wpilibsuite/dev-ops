"""File downloads, 404s and methods."""

import email.utils

import pytest

from helpers import ISO_BYTES, ISO_PATH, ISO_SIZE, NOT_FOUND_HTML, url_path
from seed import content_for, fixture


def test_full_download(worker):
    r = worker.get(ISO_PATH)
    assert r.status == 200
    assert r.body == ISO_BYTES
    assert r.headers["content-length"] == str(ISO_SIZE)
    assert r.headers["content-type"] == "application/vnd.efi.iso"
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["cache-control"] == "max-age=86400"
    assert r.headers["etag"].startswith('"') and r.headers["etag"].endswith('"')
    email.utils.parsedate_to_datetime(r.headers["last-modified"])
    assert "content-range" not in r.headers


@pytest.mark.parametrize(
    "header", ["content-length", "content-type", "etag", "last-modified", "accept-ranges", "cache-control"]
)
def test_head_matches_get(worker, header):
    g, h = worker.get(ISO_PATH), worker.head(ISO_PATH)
    assert (h.status, h.body) == (200, b"")
    assert h.headers.get(header) == g.headers.get(header)


@pytest.mark.parametrize(
    "key",
    [
        "installer/v2026.2.1/Linux/WPILib_Linux-2026.2.1.tar.gz",
        "installer/v2026.2.1/macOSArm/WPILib_macOS-Arm64-2026.2.1.dmg",
        "game-tools/readme with spaces.txt",
        "misc/sizes/999-bytes.bin",
        "misc/ünïcödé file.txt",
        "misc/100%.txt",
        "many/file-1004.txt",
    ],
)
def test_contents_and_type(worker, key):
    f = fixture(key)
    r = worker.get(url_path(key))
    assert r.status == 200
    assert r.body == content_for(key, f.size)
    assert r.headers["content-type"] == f.content_type


def test_empty_file(worker):
    r = worker.get("/misc/empty.bin")
    assert (r.status, r.body, r.headers["content-length"]) == (200, b"", "0")


def test_empty_file_ignores_range(worker):
    assert worker.get("/misc/empty.bin", range="bytes=0-10").status == 200


def test_default_content_type(worker):
    assert worker.get("/misc/no-content-type").headers["content-type"] == "application/octet-stream"


@pytest.mark.parametrize(
    "path", ["//asdasd", "/asdasd", "/installer/v2026.2.1/Win64/nope.iso", "/%E0%A4%A", ISO_PATH.lower()]
)
def test_missing_file_404_page(worker, path):
    r = worker.get(path)
    assert r.status == 404
    assert r.headers["content-type"] == "text/html"
    assert r.text == NOT_FOUND_HTML


def test_missing_file_with_range_404(worker):
    assert worker.get("/nope.iso", range="bytes=0-9").status == 404


def test_missing_file_head_404(worker):
    assert worker.head("/nope.iso").status == 404


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
@pytest.mark.parametrize("path", [ISO_PATH, "/", "/nope"])
def test_disallowed_methods(worker, method, path):
    r = worker.request(method, path)
    assert r.status == 405
    assert r.headers["allow"] == "GET, HEAD"
