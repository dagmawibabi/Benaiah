"""Polite, resumable downloader for a list of URLs.

Usage: python scripts/download_site.py URL_LIST OUT_DIR [--delay 1.0] [--limit N]

- One request at a time, with a pause between requests.
- Files already on disk are skipped, so re-running resumes the download.
- Each file is written to a temp name first, so an interrupted run leaves no
  partial pages behind.
- Every attempted URL is logged to OUT_DIR/_download_log.tsv.
- Stops by itself after too many failures in a row, rather than continuing to
  hit a server that is refusing requests.
"""
import argparse
import gzip
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import unquote, urlparse

USER_AGENT = "Mozilla/5.0 (compatible; personal-archive-download)"
MAX_ATTEMPTS = 4
MAX_CONSECUTIVE_FAILURES = 15
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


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


def fetch(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
        if resp.headers.get("Content-Encoding", "").lower() == "gzip":
            data = gzip.decompress(data)
        return resp.status, resp.geturl(), data


def fetch_with_retries(url):
    """Returns (status, final_url, data); data is None on failure."""
    status, error = None, ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return fetch(url)
        except urllib.error.HTTPError as e:
            status, error = e.code, str(e)
            if e.code not in RETRYABLE_STATUS:
                return status, error, None
            retry_after = e.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else 10 * attempt
        except Exception as e:  # connection resets and timeouts
            status, error = None, str(e)
            wait = 10 * attempt
        if attempt < MAX_ATTEMPTS:
            time.sleep(min(wait, 300))
    return status, error, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url_list")
    ap.add_argument("out_dir")
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=0, help="only attempt N new URLs")
    args = ap.parse_args()

    with open(args.url_list, encoding="utf-8") as f:
        urls = [line.strip() for line in f if line.strip()]
    os.makedirs(args.out_dir, exist_ok=True)
    log_path = os.path.join(args.out_dir, "_download_log.tsv")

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

            status, info, data = fetch_with_retries(url)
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
            time.sleep(args.delay)

    print(
        f"FINISHED saved={done} skipped={skipped} failed={failed} "
        f"{total_bytes / 1e6:.1f}MB of {len(urls)} URLs",
        flush=True,
    )


if __name__ == "__main__":
    main()
