# WPILib packages worker

The Cloudflare Worker behind **https://packages.wpilib.org**. It serves the `packages-bucket`
R2 bucket as a browsable file index and logs every download to the `packages-bucket-logs`
D1 database. It replaces the older `packages.wpilib.workers.dev` on a personal account.

All commands below are run from this directory (`cloudflare/packages`).

- `GET /some/dir/` shows a directory listing with file names, modified dates and sizes
- `GET /some/file.iso` downloads the file, with Range/resume, ETag and conditional requests
- `GET /some/dir` (no trailing slash) redirects (301) to `/some/dir/`
- Paths that don't exist return the custom 404 page (`src/404.html`)
- Downloads are written to D1 table `downloads`: path, colo, country, http_protocol,
  filesize, as_organization, timestamp

A download is logged once per full `GET`, or once per ranged `GET` starting at byte 0.
Later chunks from resumes or multi-connection download managers, `HEAD` requests,
`304`s and listings are not logged.

## Local development

```sh
npm install
npm run db:migrate:local   # create the downloads table in local D1
npm run seed:local         # upload a fake tree into the local R2 bucket (scripts/seed.py)
npm run dev                # http://localhost:8787
npm run db:logs:local      # show the latest logged downloads
```

Local R2/D1 data lives in `.wrangler/state` (gitignored). In local dev, `request.cf`
contains mock values from wrangler.

## Tests

```sh
npm test                   # uv run pytest
uv run pytest tests/test_range.py -k suffix   # run a subset
```

The tests use pytest, managed with [uv](https://docs.astral.sh/uv/) (`pyproject.toml`, `uv.lock`).
A session fixture in `tests/conftest.py` starts its own `wrangler dev` on a free port with a
temporary state directory, applies the D1 migrations, seeds R2 from the fixtures in `scripts/seed.py`, and checks:

- listings: titles, ordering, `../`, dates, size formatting, HTML escaping, unicode/space/`%`
  names, folder-marker objects, >1000 entries (pagination), every link resolving
- downloads: bytes, headers, HEAD, empty files, default content type, 404 page, 405s,
  `/dir` to `/dir/` redirects
- ranges: satisfiable/clamped/suffix ranges, 416, ignored (multi-range/malformed) ranges,
  reassembling a file from chunks
- conditionals: If-None-Match, If-Modified-Since, If-Match, If-Unmodified-Since, If-Range
- D1 logging: row contents, and which requests are (not) logged

It doesn't touch your `.wrangler/state` dev data. Set `WORKER_TEST_KEEP=1` to keep the temp
state directory for debugging.

## Cloudflare resources (WPILib account)

| What | Name |
| --- | --- |
| Worker | `packages` (custom domain `packages.wpilib.org`, also `packages.wpilib-04f.workers.dev`) |
| R2 bucket | `packages-bucket` (binding `BUCKET`) |
| D1 database | `packages-bucket-logs` (binding `DB`, id in `wrangler.jsonc`) |

To recreate from scratch on another account:

```sh
npx wrangler login
npx wrangler r2 bucket create packages-bucket
npx wrangler d1 create packages-bucket-logs   # put the printed database_id into wrangler.jsonc
npm run db:migrate:remote
npm run deploy
```

Files larger than 300 MiB can't be uploaded with `wrangler r2 object put`. Use R2's
**Super Slurper** (dashboard: R2, then Data Migration), `rclone`, or any S3 client with R2 API
credentials.

## CI / deployment

`.github/workflows/cloudflare-packages.yml` (at the repository root) runs on pushes and PRs
that touch `cloudflare/packages/`. It typechecks, does a dry-run bundle, and runs the
end-to-end tests. When the tests pass on a push to `main` of `wpilibsuite/dev-ops` (or a
manual "Run workflow" on `main`), it applies any new D1 migrations to the remote
database and deploys the worker. Forks and other branches never deploy, and deploys on
`main` are never cancelled mid-run.

Required repository secrets:

| Secret | Value |
| --- | --- |
| `CLOUDFLARE_ACCOUNT_ID` | the WPILib Cloudflare account ID |
| `CLOUDFLARE_API_TOKEN` | an API token with **Workers Scripts: Edit** and **D1: Edit** on that account |

## Example queries

```sh
npx wrangler d1 execute packages-bucket-logs --remote --command \
  "SELECT path, COUNT(*) n, SUM(filesize)/1e9 AS gb FROM downloads GROUP BY path ORDER BY n DESC LIMIT 20"
npx wrangler d1 execute packages-bucket-logs --remote --command \
  "SELECT country, COUNT(*) n FROM downloads WHERE timestamp >= '2026-01-01' GROUP BY country ORDER BY n DESC"
```
