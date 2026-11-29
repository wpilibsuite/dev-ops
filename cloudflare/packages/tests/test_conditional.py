"""Conditional requests (ETag / dates / If-Range)."""

import datetime as dt
import email.utils

import pytest

from helpers import ISO_PATH, ISO_SIZE, http_date

NOW = dt.datetime.now(dt.timezone.utc)
FUTURE = http_date(NOW + dt.timedelta(days=1))


@pytest.fixture(scope="module")
def validators(worker):
    h = worker.head(ISO_PATH).headers
    last_modified = h["last-modified"]
    return {
        "etag": h["etag"],
        "last_modified": last_modified,
        "past": http_date(email.utils.parsedate_to_datetime(last_modified) - dt.timedelta(days=1)),
    }


def test_if_none_match_current(worker, validators):
    r = worker.get(ISO_PATH, if_none_match=validators["etag"])
    assert (r.status, r.body) == (304, b"")
    assert r.headers["etag"] == validators["etag"]


def test_if_none_match_other(worker):
    assert worker.get(ISO_PATH, if_none_match='"other"').status == 200


def test_if_none_match_beats_range(worker, validators):
    assert worker.get(ISO_PATH, if_none_match=validators["etag"], range="bytes=0-9").status == 304


@pytest.mark.parametrize("when, status", [("future", 304), ("last_modified", 304), ("past", 200)])
def test_if_modified_since(worker, validators, when, status):
    value = FUTURE if when == "future" else validators[when]
    assert worker.get(ISO_PATH, if_modified_since=value).status == status


@pytest.mark.parametrize("current, status", [(True, 200), (False, 412)])
def test_if_match(worker, validators, current, status):
    assert worker.get(ISO_PATH, if_match=validators["etag"] if current else '"nope"').status == status


@pytest.mark.parametrize("when, status", [("past", 412), ("future", 200)])
def test_if_unmodified_since(worker, validators, when, status):
    value = FUTURE if when == "future" else validators[when]
    assert worker.get(ISO_PATH, if_unmodified_since=value).status == status


@pytest.mark.parametrize(
    "kind, status",
    [
        ("etag", 206),
        ("last_modified", 206),
        ("stale_etag", 200),
        ("weak_etag", 200),  # weak validators never allow a range
        ("past", 200),
        ("garbage", 200),
    ],
)
def test_if_range(worker, validators, kind, status):
    value = {
        "stale_etag": '"stale-etag"',
        "weak_etag": "W/" + validators["etag"],
        "garbage": "garbage",
    }.get(kind) or validators[kind]
    r = worker.get(ISO_PATH, range="bytes=0-9", if_range=value)
    assert r.status == status
    assert len(r.body) == (10 if status == 206 else ISO_SIZE)
