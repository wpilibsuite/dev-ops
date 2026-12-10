-- One row per file download served by the worker.
CREATE TABLE IF NOT EXISTS downloads (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  path            TEXT    NOT NULL,           -- R2 object key, e.g. installer/v2026.2.1/Win64/WPILib_Windows-2026.2.1.iso
  colo            TEXT,                       -- Cloudflare data center (request.cf.colo), e.g. EWR
  country         TEXT,                       -- ISO 3166-1 alpha-2 (request.cf.country)
  http_protocol   TEXT,                       -- request.cf.httpProtocol, e.g. HTTP/2, HTTP/3
  filesize        INTEGER NOT NULL,           -- full object size in bytes
  as_organization TEXT,                       -- request.cf.asOrganization, e.g. Comcast Cable
  timestamp       TEXT    NOT NULL            -- ISO 8601 UTC, e.g. 2026-11-28T19:30:00.000Z
);

CREATE INDEX IF NOT EXISTS idx_downloads_timestamp ON downloads (timestamp);
CREATE INDEX IF NOT EXISTS idx_downloads_path ON downloads (path);
