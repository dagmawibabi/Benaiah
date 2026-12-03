# Updating the Got Questions map

The page at `/got-questions-map` shows how Got Questions articles link to each other, in English and Amharic. It reads two files:

- `static/got-questions-map-data/en.json`
- `static/got-questions-map-data/amharic.json`

You make those files with two Python scripts. First you download article pages from gotquestions.org. Then you build the link graph from the downloaded pages. You need Python 3.8 or newer and nothing else: the scripts install no packages.

## What's where

| Path | What it is |
| --- | --- |
| `scripts/got-questions-map/download_site.py` | Downloads every page in a URL list. |
| `scripts/got-questions-map/build_graph.py` | Reads the downloaded pages and writes `en.json` and `amharic.json`. |
| `data/got-questions-map/gotquestions-urls.txt` | Every known URL on the site, in all languages (about 144,000). |
| `data/got-questions-map/gotquestions-urls-english.txt` | Only the English URLs (about 11,000). |
| `data/got-questions-map/gotquestions-urls-amharic.txt` | Only the Amharic URLs (283). |
| `data/got-questions-map/site/` | The downloaded pages. **Not in git** (too many files). Each person keeps their own copy. |

## Updating the map

Run all commands from the project root.

### 1. Download pages

```
python scripts/got-questions-map/download_site.py data/got-questions-map/gotquestions-urls-amharic.txt data/got-questions-map/site
python scripts/got-questions-map/download_site.py data/got-questions-map/gotquestions-urls-english.txt data/got-questions-map/site
```

- The Amharic list takes about 5 minutes. The English list takes several hours, with a one-second pause between pages.
- **You can stop at any time** (Ctrl+C) and run the same command again later. Pages already in `site/` are skipped, so the download picks up where it stopped.
- To do a small batch, add `--limit 500` to fetch only 500 new pages.
- Don't lower `--delay` below 1. The pause keeps the load on the Got Questions server light.
- If the server refuses 15 requests in a row, the script stops on its own. Wait a while before you try again.
- Every attempt is logged to `data/got-questions-map/site/_download_log.tsv`. Lines that start with `FAIL` are pages that didn't download.
### 2. Build the graph

```
python scripts/got-questions-map/build_graph.py data/got-questions-map/gotquestions-urls.txt data/got-questions-map/site static/got-questions-map-data
```

This takes a few seconds. It overwrites `en.json` and `amharic.json` and prints a summary like:

```
en: articles=10599 scanned=4931 links=37884 size=1.29MB
amharic: articles=256 scanned=256 links=292 size=0.05MB
```

`scanned` is how many articles had a downloaded page. Every article in the URL list appears on the map, but only scanned ones show their links. The more pages you download, the more connected the map gets.

### 3. Check and commit

1. Run `pnpm dev` and open `/got-questions-map` to look at the result.
2. Commit the two JSON files in `static/got-questions-map-data/`. The downloaded pages in `site/` stay on your machine.

## Before you commit new JSON

The graph is only as complete as **your** `site/` folder. If you have downloaded fewer pages than the last person did, your build has a smaller `scanned` number than the one in git. Committing it would make the map worse.

Before you commit, compare the `scanned` count in the summary against the current files:

```
git show HEAD:static/got-questions-map-data/en.json | python -c "import json,sys; print(json.load(sys.stdin)['meta'])"
```

Only commit if your numbers are the same or higher.

## Adding new URLs

The URL lists in `data/got-questions-map/` were collected once, in November 2026. No script in this repo refreshes them. To add an article Got Questions has published since then, add its full URL on a new line in `gotquestions-urls.txt`. Add it to the English or Amharic list too, then run steps 1 and 2.
