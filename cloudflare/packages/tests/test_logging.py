"""D1 download logging."""

import datetime as dt
import re

import pytest

from helpers import ISO_KEY, ISO_PATH, ISO_SIZE


@pytest.fixture(autouse=True)
def clean_downloads(worker):
    worker.clear_downloads()


def test_full_download_row(worker):
    before = dt.datetime.now(dt.timezone.utc)
    worker.get(ISO_PATH)
    (row,) = worker.downloads(1)
    assert row["path"] == ISO_KEY
    assert row["filesize"] == ISO_SIZE
    for col in ["colo", "country", "as_organization"]:
        assert isinstance(row[col], str) and row[col], col
    assert re.fullmatch(r"[A-Z]{2}", row["country"])
    assert row["http_protocol"].startswith("HTTP/")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", row["timestamp"])
    ts = dt.datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
    assert abs((ts - before).total_seconds()) <= 60


def test_path_is_decoded_key(worker):
    worker.get("/game-tools/readme%20with%20spaces.txt")
    (row,) = worker.downloads(1)
    assert row["path"] == "game-tools/readme with spaces.txt"
    assert row["filesize"] == 512


def test_first_range_chunk_logged_with_full_size(worker):
    worker.get(ISO_PATH, range="bytes=0-99")
    (row,) = worker.downloads(1)
    assert row["filesize"] == ISO_SIZE


def test_stale_if_range_full_download_logged(worker):
    worker.get(ISO_PATH, range="bytes=100-199", if_range='"stale"')  # served as a full 200
    assert len(worker.downloads(1)) == 1


def test_one_row_per_download(worker):
    for _ in range(3):
        worker.get(ISO_PATH)
    assert len(worker.downloads(3)) == 3


def test_not_logged(worker):
    etag = worker.head(ISO_PATH).headers["etag"]
    requests = [
        ("HEAD", ISO_PATH, {}),
        ("GET", ISO_PATH, {"range": "bytes=100-199"}),  # later chunk of a resume
        ("GET", ISO_PATH, {"range": "bytes=-100"}),
        ("GET", ISO_PATH, {"range": "bytes=9999999-"}),  # 416
        ("GET", ISO_PATH, {"if-none-match": etag}),  # 304
        ("GET", ISO_PATH, {"if-match": '"nope"'}),  # 412
        ("GET", "/installer/", {}),  # listing
        ("GET", "/installer", {}),  # redirect
        ("GET", "/nope.iso", {}),  # 404
        ("POST", ISO_PATH, {}),  # 405
    ]
    for method, path, headers in requests:
        worker.request(method, path, headers)
    assert worker.downloads(0) == []
