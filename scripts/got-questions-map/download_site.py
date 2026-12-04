"""Polite, resumable downloader for a list of URLs.

Usage: python scripts/download_site.py URL_LIST OUT_DIR [--delay 0.5] [--limit N]

- One request at a time, starting at most one request every --delay seconds.
- Reuses one open connection per host, so each page skips a new TLS handshake.
  That is faster here and lighter on the server.
- Slows down by itself (doubles the delay, up to 10 seconds) whenever the server
  answers that it is busy (429, 502, 503 or 504), and returns to --delay once
  the server has answered 25 pages in a row without complaint.
- Files already on disk are skipped, so re-running resumes the download.
- Each file is written to a temp name first, so an interrupted run leaves no
  partial pages behind.
- Every attempted URL is logged to OUT_DIR/_download_log.tsv.
- Stops by itself after too many failures in a row, rather than continuing to
  hit a server that is refusing requests.
"""
import argparse
import gzip
import http.client
import os
import sys
import time
from urllib.parse import unquote, urljoin, urlparse

USER_AGENT = "Mozilla/5.0 (compatible; personal-archive-download)"
MAX_ATTEMPTS = 4
MAX_CONSECUTIVE_FAILURES = 15
MAX_REDIRECTS = 5
MAX_DELAY = 10.0
CALM_PAGES = 25
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
BUSY_STATUS = {429, 502, 503, 504}
REDIRECT_STATUS = {301, 302, 303, 307, 308}


def local_path(url, out_dir):
    path = unquote(urlparse(url).path)
    if path in ("", "/"):
        rel = "index.html"
    elif path.endswith("/") or not os.path.splitext(path)[1]:
        # Extensionless URLs like /Amharic are folders: their pages live inside them.
        rel = path.strip("/") + "/index.html"
    else:
        rel = path.lstrip("/")
    full = os.path.normpath(os.path.join(out_dir, rel))
    root = os.path.normpath(out_dir)
    if os.path.commonpath([root, full]) != root:
        raise ValueError(f"path escapes output folder: {url}")
    return full


class HTTPStatusError(Exception):
    def __init__(self, code, headers, url):
        super().__init__(f"HTTP Error {code}: {url}")
        self.code, self.headers = code, headers


class Fetcher:
    """Keeps one open connection per host and reuses it for every page."""

    def __init__(self):
        self.connections = {}

    def close(self, key):
        conn = self.connections.pop(key, None)
        if conn:
            conn.close()

    def _get(self, url):
        parsed = urlparse(url)
        key = (parsed.scheme, parsed.netloc)
        path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
        for attempt in range(2):
            conn = self.connections.get(key)
            reused = conn is not None
            if not reused:
                make = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
                conn = self.connections[key] = make(parsed.netloc, timeout=60)
            try:
                conn.request("GET", path, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
            except Exception as e:
                self.close(key)
                # Servers close connections that sit idle: open a new one once.
                if reused and attempt == 0 and isinstance(e, ConnectionError):
                    continue
                raise
            if resp.will_close:
                self.close(key)
            return resp, data

    def fetch(self, url):
        """Returns (status, final_url, data), following redirects."""
        for _ in range(MAX_REDIRECTS + 1):
            resp, data = self._get(url)
            location = resp.getheader("Location")
            if resp.status in REDIRECT_STATUS and location:
                url = urljoin(url, location)
                continue
            if resp.status >= 300:
                raise HTTPStatusError(resp.status, resp.headers, url)
            if (resp.getheader("Content-Encoding") or "").lower() == "gzip":
                data = gzip.decompress(data)
            return resp.status, url, data
        raise HTTPStatusError(resp.status, resp.headers, url)  # too many redirects


def fetch_with_retries(fetcher, url, log):
    """Returns (status, final_url_or_error, data, busy); data is None on failure.

    busy is the last "server busy" status seen on any attempt, or None.
    Each retry is logged as a RETRY line.
    """
    status, error, busy = None, "", None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return (*fetcher.fetch(url), busy)
        except HTTPStatusError as e:
            status, error = e.code, str(e)
            if e.code in BUSY_STATUS:
                busy = e.code
            if e.code not in RETRYABLE_STATUS:
                return status, error, None, busy
            retry_after = e.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else 10 * attempt
        except Exception as e:  # connection resets and timeouts
            status, error = None, str(e)
            wait = 10 * attempt
        if attempt < MAX_ATTEMPTS:
            log.write(f"RETRY\t{status}\t{url}\t{error}\n")
            log.flush()
            time.sleep(min(wait, 300))
    return status, error, None, busy


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url_list")
    ap.add_argument("out_dir")
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between the starts of two requests")
    ap.add_argument("--limit", type=int, default=0, help="only attempt N new URLs")
    args = ap.parse_args()

    with open(args.url_list, encoding="utf-8") as f:
        urls = [line.strip() for line in f if line.strip()]
    os.makedirs(args.out_dir, exist_ok=True)
    log_path = os.path.join(args.out_dir, "_download_log.tsv")

    fetcher = Fetcher()
    delay, calm = args.delay, 0
    done = skipped = failed = consecutive = attempted = total_bytes = 0
    started = time.time()
    with open(log_path, "a", encoding="utf-8") as log:
        for i, url in enumerate(urls, 1):
            dest = local_path(url, args.out_dir)
            if os.path.exists(dest):
                skipped += 1
                continue
            if args.limit and attempted >= args.limit:
                break
            attempted += 1

            request_started = time.time()
            status, info, data, busy = fetch_with_retries(fetcher, url, log)
            if data is None:
                failed += 1
                consecutive += 1
                log.write(f"FAIL\t{status}\t{url}\t{info}\n")
            else:
                consecutive = 0
                done += 1
                total_bytes += len(data)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                tmp = dest + ".part"
                with open(tmp, "wb") as out:
                    out.write(data)
                os.replace(tmp, dest)
                log.write(f"OK\t{status}\t{url}\t{info}\n")
            log.flush()

            # Slow down when the server says it is busy; speed back up once it
            # has answered CALM_PAGES pages in a row without complaint.
            if busy:
                calm = 0
                if delay < MAX_DELAY:
                    delay = min(max(delay, 0.5) * 2, MAX_DELAY)
                    print(f"SLOWING DOWN: server busy ({busy}), delay is now {delay:.1f}s", flush=True)
            elif data is not None and delay > args.delay:
                calm += 1
                if calm >= CALM_PAGES:
                    calm = 0
                    delay = max(args.delay, delay / 2)
                    print(f"SPEEDING UP: delay is now {delay:.1f}s", flush=True)
            if attempted % 100 == 0:
                mins = (time.time() - started) / 60
                print(
                    f"[{i}/{len(urls)}] saved={done} skipped={skipped} failed={failed} "
                    f"{total_bytes / 1e6:.1f}MB {mins:.1f}min",
                    flush=True,
                )
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                print(f"STOPPED: {consecutive} failures in a row at {url}", flush=True)
                sys.exit(2)
            # The delay is the shortest time between the starts of two requests,
            # so a page that took longer than that to download is not paused after.
            time.sleep(max(0.0, delay - (time.time() - request_started)))

    print(
        f"FINISHED saved={done} skipped={skipped} failed={failed} "
        f"{total_bytes / 1e6:.1f}MB of {len(urls)} URLs",
        flush=True,
    )


if __name__ == "__main__":
    main()
