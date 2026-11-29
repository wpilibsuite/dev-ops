"""Range requests."""

import pytest

from helpers import ISO_BYTES, ISO_PATH, ISO_SIZE

LAST = ISO_SIZE - 1


@pytest.mark.parametrize(
    "header, start, end",
    [
        ("bytes=0-99", 0, 99),
        ("bytes=100-199", 100, 199),
        ("bytes=0-0", 0, 0),
        (f"bytes={LAST}-{LAST}", LAST, LAST),
        ("bytes=2400000-", 2_400_000, LAST),
        ("bytes=2499000-99999999", 2_499_000, LAST),  # end clamped to file size
        ("bytes=-100", ISO_SIZE - 100, LAST),
        ("bytes=-99999999", 0, LAST),  # suffix longer than the file
        ("bytes=0-", 0, LAST),
        ("Bytes=10-19", 10, 19),
        ("bytes = 10 - 19", 10, 19),
    ],
)
def test_satisfiable(worker, header, start, end):
    r = worker.get(ISO_PATH, range=header)
    assert r.status == 206
    assert r.headers["content-range"] == f"bytes {start}-{end}/{ISO_SIZE}"
    assert r.headers["content-length"] == str(end - start + 1)
    assert r.body == ISO_BYTES[start : end + 1]


@pytest.mark.parametrize("header", [f"bytes={ISO_SIZE}-", "bytes=9999999-99999999", "bytes=-0"])
def test_unsatisfiable(worker, header):
    r = worker.get(ISO_PATH, range=header)
    assert r.status == 416
    assert r.headers["content-range"] == f"bytes */{ISO_SIZE}"
    assert r.body == b""


@pytest.mark.parametrize("header", ["bytes=0-1,5-6", "bytes=5-1", "items=0-5", "bytes=abc", "bytes=-", "bytes=1-2-3"])
def test_ignored_ranges_return_full_file(worker, header):
    r = worker.get(ISO_PATH, range=header)
    assert r.status == 200
    assert "content-range" not in r.headers
    assert r.headers["content-length"] == str(ISO_SIZE)
    assert r.body == ISO_BYTES


def test_resume_reassembles_file(worker):
    chunks, pos, step = [], 0, 700_000
    while pos < ISO_SIZE:
        r = worker.get(ISO_PATH, range=f"bytes={pos}-{pos + step - 1}")
        assert r.status == 206
        chunks.append(r.body)
        pos += len(r.body)
    assert b"".join(chunks) == ISO_BYTES
