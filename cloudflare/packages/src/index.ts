import NOT_FOUND_HTML from "./404.html";

export interface Env {
  BUCKET: R2Bucket;
  DB: D1Database;
}

const FILE_CACHE_CONTROL = "max-age=86400";

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method Not Allowed", { status: 405, headers: { allow: "GET, HEAD" } });
    }

    const url = new URL(request.url);
    let key: string;
    try {
      key = decodeURIComponent(url.pathname.slice(1)); // drop the single leading "/"
    } catch {
      return notFound();
    }

    if (key === "" || key.endsWith("/")) {
      return listDirectory(env, key, request.method === "HEAD");
    }
    return serveFile(request, env, ctx, key, url);
  },
} satisfies ExportedHandler<Env>;

// ---------------------------------------------------------------------------
// Downloads
// ---------------------------------------------------------------------------

async function serveFile(
  request: Request,
  env: Env,
  ctx: ExecutionContext,
  key: string,
  url: URL,
): Promise<Response> {
  if (request.method === "HEAD") {
    const meta = await env.BUCKET.head(key);
    if (meta === null) return missing(env, key, url);
    const headers = fileHeaders(meta);
    headers.set("content-length", String(meta.size));
    return new Response(null, { headers });
  }

  // Resolve the Range header ourselves (single range only), since we need the file size
  // to validate it and to honour If-Range.
  let range: { offset: number; length: number } | undefined;
  const rangeHeader = request.headers.get("range");
  if (rangeHeader !== null) {
    const meta = await env.BUCKET.head(key);
    if (meta === null) return missing(env, key, url);
    if (ifRangeMatches(request.headers.get("if-range"), meta)) {
      const parsed = parseRange(rangeHeader, meta.size);
      if (parsed === "unsatisfiable") {
        const headers = fileHeaders(meta);
        headers.set("content-range", `bytes */${meta.size}`);
        return new Response(null, { status: 416, headers });
      }
      // "ignore" (malformed or multi-range) falls back to a normal 200 of the whole file.
      if (parsed !== "ignore") range = parsed;
    }
  }

  const object = await env.BUCKET.get(key, { range, onlyIf: request.headers });
  if (object === null) return missing(env, key, url);

  const headers = fileHeaders(object);

  // get() with onlyIf returns an object without a body when a precondition fails.
  if (!("body" in object)) {
    const status = request.headers.has("if-none-match") || request.headers.has("if-modified-since") ? 304 : 412;
    return new Response(null, { status, headers });
  }

  let status = 200;
  if (range) {
    status = 206;
    headers.set("content-range", `bytes ${range.offset}-${range.offset + range.length - 1}/${object.size}`);
    headers.set("content-length", String(range.length));
  } else {
    headers.set("content-length", String(object.size));
  }

  // Count a download once: full GETs, or the first chunk of a ranged/resumable download.
  // Later chunks (offset > 0) from download managers / resumes are not logged again.
  if (!range || range.offset === 0) {
    ctx.waitUntil(logDownload(env, request, key, object.size));
  }

  return new Response((object as R2ObjectBody).body, { status, headers });
}

function fileHeaders(object: R2Object): Headers {
  const headers = new Headers();
  object.writeHttpMetadata(headers);
  headers.set("etag", object.httpEtag);
  headers.set("last-modified", object.uploaded.toUTCString());
  headers.set("accept-ranges", "bytes");
  if (!headers.has("cache-control")) headers.set("cache-control", FILE_CACHE_CONTROL);
  if (!headers.has("content-type")) headers.set("content-type", "application/octet-stream");
  return headers;
}

/** Not a file: redirect "/dir" -> "/dir/" if it is a directory, otherwise 404. */
async function missing(env: Env, key: string, url: URL): Promise<Response> {
  const dir = await env.BUCKET.list({ prefix: key + "/", limit: 1 });
  if (dir.objects.length > 0 || dir.delimitedPrefixes.length > 0) {
    url.pathname += "/";
    return Response.redirect(url.toString(), 301);
  }
  return notFound();
}

/**
 * RFC 9110 13.1.5: a Range is only honoured if If-Range (when present) still identifies the
 * current file. Otherwise the client must get the whole (new) file, never a partial mix.
 */
function ifRangeMatches(ifRange: string | null, object: R2Object): boolean {
  if (ifRange === null) return true;
  const v = ifRange.trim();
  if (v.startsWith("W/")) return false; // weak ETags never match for ranges
  if (v.startsWith('"')) return v === object.httpEtag;
  const date = Date.parse(v);
  return !Number.isNaN(date) && date === Math.floor(object.uploaded.getTime() / 1000) * 1000;
}

/**
 * Parse a single "bytes=" range against a file of `size` bytes.
 * Returns "ignore" for headers we don't serve as ranges (malformed, multi-range, empty file),
 * and "unsatisfiable" when the range lies entirely beyond the end of the file.
 */
function parseRange(header: string, size: number): { offset: number; length: number } | "ignore" | "unsatisfiable" {
  const m = /^\s*bytes\s*=\s*(\d*)\s*-\s*(\d*)\s*$/i.exec(header);
  if (!m || (m[1] === "" && m[2] === "")) return "ignore";
  if (size === 0) return "ignore";

  if (m[1] === "") {
    // suffix: last N bytes
    const n = Number(m[2]);
    if (n === 0) return "unsatisfiable";
    const length = Math.min(n, size);
    return { offset: size - length, length };
  }

  const start = Number(m[1]);
  if (start >= size) return "unsatisfiable";
  let end = m[2] === "" ? size - 1 : Number(m[2]);
  if (end < start) return "ignore";
  end = Math.min(end, size - 1);
  return { offset: start, length: end - start + 1 };
}

async function logDownload(env: Env, request: Request, key: string, size: number): Promise<void> {
  const cf = (request.cf ?? {}) as IncomingRequestCfProperties;
  try {
    await env.DB.prepare(
      `INSERT INTO downloads (path, colo, country, http_protocol, filesize, as_organization, timestamp)
       VALUES (?, ?, ?, ?, ?, ?, ?)`,
    )
      .bind(
        key,
        cf.colo ?? null,
        cf.country ?? null,
        cf.httpProtocol ?? null,
        size,
        cf.asOrganization ?? null,
        new Date().toISOString(),
      )
      .run();
  } catch (err) {
    console.error("failed to log download", key, err);
  }
}

// ---------------------------------------------------------------------------
// Directory listing
// ---------------------------------------------------------------------------

interface Entry {
  name: string;
  href: string;
  modified: string;
  size: string;
}

async function listDirectory(env: Env, prefix: string, isHead: boolean): Promise<Response> {
  const dirs = new Set<string>();
  const files: R2Object[] = [];

  let cursor: string | undefined;
  do {
    const page = await env.BUCKET.list({ prefix, delimiter: "/", cursor, include: [] });
    for (const p of page.delimitedPrefixes) dirs.add(p);
    for (const o of page.objects) if (o.key !== prefix) files.push(o); // skip "folder marker" objects
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);

  if (prefix !== "" && dirs.size === 0 && files.length === 0) return notFound();

  const entries: Entry[] = [];
  if (prefix !== "") entries.push({ name: "../", href: "../", modified: "-", size: "-" });
  for (const d of [...dirs].sort()) {
    const name = d.slice(prefix.length); // "v2026.2.1/"
    entries.push({ name, href: encodeURIComponent(name.slice(0, -1)) + "/", modified: "-", size: "-" });
  }
  for (const f of files.sort((a, b) => (a.key < b.key ? -1 : 1))) {
    const name = f.key.slice(prefix.length);
    entries.push({ name, href: encodeURIComponent(name), modified: formatDate(f.uploaded), size: formatSize(f.size) });
  }

  const headers = { "content-type": "text/html", "cache-control": "no-store" };
  return new Response(isHead ? null : renderListing(prefix === "" ? "/" : prefix, entries), { headers });
}

function renderListing(title: string, entries: Entry[]): string {
  const rows = entries
    .map(
      (e) =>
        `      <tr><td><a href="${escapeHtml(e.href)}">${escapeHtml(e.name)}</a></td><td>${e.modified}</td><td>${e.size}</td></tr>`,
    )
    .join("\n");
  const t = escapeHtml(title);
  return `<!DOCTYPE html>
<html>
  <head>
    <title>Index of ${t}</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta charset="utf-8">
    <style type="text/css">
      td { padding-right: 16px; text-align: right; font-family: monospace }
      td:nth-of-type(1) { text-align: left; overflow-wrap: anywhere }
      td:nth-of-type(3) { white-space: nowrap }
      th { text-align: left; }
      @media (prefers-color-scheme: dark) {
        body {
          color: white;
          background-color: #1c1b22;
        }
        a {
          color: #3391ff;
        }
        a:visited {
          color: #C63B65;
        }
      }
    </style>
  </head>
  <body>
    <h1>Index of ${t}</h1>
    <table>
      <tr><th>Filename</th><th>Modified</th><th>Size</th></tr>
${rows}
    </table>
  </body>
</html>
`;
}

// "2026-01-16 08:23Z"
function formatDate(d: Date): string {
  return d.toISOString().slice(0, 16).replace("T", " ") + "Z";
}

// Decimal units, one decimal place: "2.5 GB", "812.3 kB", "512 B"
function formatSize(bytes: number): string {
  const units = ["B", "kB", "MB", "GB", "TB"];
  let i = 0;
  let n = bytes;
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000;
    i++;
  }
  return i === 0 ? `${n} B` : `${n.toFixed(1)} ${units[i]}`;
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

function notFound(): Response {
  return new Response(NOT_FOUND_HTML, { status: 404, headers: { "content-type": "text/html" } });
}
