"""Builds the English and Amharic article link graphs from the downloaded pages.

Usage: python scripts/build_graph.py URL_LIST SITE_DIR OUT_DIR

Writes OUT_DIR/en.json and OUT_DIR/amharic.json.

A connection is either:
- a link written in an article's body or "Related Articles" block, or
- inherited from English. Many translations contain no links to each other, only
  a link to their English original. If two English articles connect, their
  translations in the same language are connected too.

Site chrome, index pages and external links don't count. No article text is
written to the output, only titles, short labels, topics and links. Safe to
re-run at any time: pages not downloaded yet are kept as unscanned nodes.
"""
import collections
import html
import json
import os
import re
import sys
from datetime import date
from urllib.parse import unquote, urlparse

ORIGIN = "www.gotquestions.org"
ENGLISH = ""  # English pages sit at the site root
AMHARIC = "Amharic"
HUB = re.compile(r"^(content[_-]|questions-about-|index$)", re.I)
TITLE = re.compile(r'<span itemprop="name headline"[^>]*>(.*?)</span>|<h1[^>]*>(.*?)</h1>', re.S)
BODY_NEW = re.compile(r'<div itemprop="articleBody">(.*?)(?=<div class="related|<center><strong class="return"|</section>)', re.S)
BODY_OLD = re.compile(r'<div class="content">(.*?)(?=<div class="related|<center><strong class="return"|</section>)', re.S)
ANSWER_LABEL = re.compile(r'<div class="label\b')
RELATED = re.compile(r'<div class="related topics">(.*?)</div>', re.S)
LINK = re.compile(r'<a\b[^>]*?href=["\']?([^"\'\s>]+)["\']?[^>]*>(.*?)</a>', re.S | re.I)
CRUMB = re.compile(r'<a itemprop="item"[^>]*><span itemprop="name">(.*?)</span></a>', re.S)
TAG = re.compile(r"<[^>]+>")
QUESTION_PREFIX = re.compile(r"^(what|who)\s+(is|are|was|were)(\s+(the|a|an))?\s+", re.I)
MAX_LABEL = 34


def text_of(fragment):
    return " ".join(html.unescape(TAG.sub("", fragment)).split())


def split_url(href, folder=ENGLISH):
    """Returns (folder, slug) for a link to an on-site .html page, otherwise None."""
    parsed = urlparse(href.strip())
    if parsed.scheme not in ("", "http", "https") or parsed.netloc not in ("", ORIGIN):
        return None
    path = unquote(parsed.path)
    if not path.lower().endswith(".html"):
        return None
    if not parsed.netloc and not path.startswith("/"):
        path = path[2:] if path.startswith("./") else path
        if path.startswith("../"):
            return None
        path = f"{folder}/{path}" if folder else path
    parts = path.strip("/").split("/")
    if len(parts) == 1:
        return ENGLISH, parts[0][:-5]
    if len(parts) == 2:
        return parts[0], parts[1][:-5]
    return None


def fallback_label(title):
    text = QUESTION_PREFIX.sub("", title).rstrip("?፧").strip()
    text = text[:1].upper() + text[1:]
    if len(text) > MAX_LABEL:
        text = text[: MAX_LABEL - 1].rsplit(" ", 1)[0] + "…"
    return text


class Language:
    def __init__(self, folder, slugs):
        self.folder = folder
        self.slugs = list(dict.fromkeys(slugs))
        self.by_lower = {s.lower(): s for s in self.slugs}
        self.titles, self.topics, self.related_titles = {}, {}, {}
        self.anchors = collections.defaultdict(collections.Counter)
        self.edges, self.twin = {}, {}
        self.scanned, self.not_articles = set(), set()

    def full_title(self, slug):
        title = self.titles.get(slug) or self.related_titles.get(slug)
        if not title:
            bare = re.sub(rf"^{re.escape(self.folder)}-", "", slug, flags=re.I) if self.folder else slug
            title = bare.replace("-", " ")
        return title[:1].upper() + title[1:]

    def resolve(self, href):
        target = split_url(href, self.folder)
        if not target or target[0].lower() != self.folder.lower():
            return None
        return self.by_lower.get(target[1].lower())

    def scan(self, site_dir, english_slugs):
        for slug in self.slugs:
            path = os.path.join(site_dir, self.folder, slug + ".html")
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                page = f.read()
            body = BODY_NEW.search(page)
            if not body:
                old = BODY_OLD.search(page)
                # Translated articles carry both a question and an answer label.
                body = old if old and len(ANSWER_LABEL.findall(old.group(1))) >= 2 else None
            if not body:  # index, form or other page with no article in it
                self.not_articles.add(slug)
                continue
            self.scanned.add(slug)
            title = TITLE.search(page)
            self.titles[slug] = text_of(title.group(1) or title.group(2)) if title else ""
            # The first two breadcrumbs are always Home and the content index.
            crumbs = [text_of(c) for c in CRUMB.findall(page)][2:]
            self.topics[slug] = crumbs[0] if crumbs else ""

            out = []
            for href, anchor in LINK.findall(body.group(1)):
                target = self.resolve(href)
                if target and target != slug:
                    out.append(target)
                    words = text_of(anchor).strip("“”\"' ")
                    if 2 < len(words) <= MAX_LABEL and words[0].isalnum() and "/" not in words and not words.endswith("?"):
                        self.anchors[target][words] += 1
                elif self.folder:
                    other = split_url(href, self.folder)
                    if other and other[0] == ENGLISH and other[1].lower() in english_slugs:
                        self.twin[slug] = english_slugs[other[1].lower()]
            block = RELATED.search(page)
            if block:
                for href, anchor in LINK.findall(block.group(1)):
                    target = self.resolve(href)
                    if target and target != slug:
                        out.append(target)
                        self.related_titles.setdefault(target, text_of(anchor))
            self.edges[slug] = list(dict.fromkeys(out))

    def inherit_from(self, english):
        translation_of = {}
        for slug, english_slug in self.twin.items():
            translation_of.setdefault(english_slug, slug)
        added = 0
        for slug, english_slug in self.twin.items():
            current = self.edges.setdefault(slug, [])
            known = set(current)
            for english_target in english.edges.get(english_slug, []):
                target = translation_of.get(english_target)
                if target and target != slug and target not in known:
                    current.append(target)
                    known.add(target)
                    added += 1
        return added

    def payload(self):
        nodes = sorted(s for s in self.slugs if s not in self.not_articles)
        index = {s: i for i, s in enumerate(nodes)}
        topic_names = sorted({t for t in self.topics.values() if t})
        topic_index = {t: i for i, t in enumerate(topic_names)}

        # Each article gets its own label. The most-linked article keeps a shared
        # phrase like "Trinity"; others use their next phrase, or their own title.
        labels, taken = {}, set()
        for slug in sorted(nodes, key=lambda s: -sum(self.anchors[s].values())):
            title = self.full_title(slug)
            options = [phrase for phrase, _ in self.anchors[slug].most_common()] + [fallback_label(title), title]
            options = [o[:1].upper() + o[1:] for o in options]
            labels[slug] = next((o for o in options if o.lower() not in taken), options[-1])
            taken.add(labels[slug].lower())

        rows = [[s, self.full_title(s), labels[s], topic_index.get(self.topics.get(s), -1), int(s in self.scanned)] for s in nodes]
        links = [[index[t] for t in self.edges.get(s, []) if t in index] for s in nodes]
        base = f"https://{ORIGIN}/" + (f"{self.folder}/" if self.folder else "")
        return {
            "meta": {"articles": len(nodes), "scanned": len(self.scanned), "links": sum(map(len, links)),
                     "built": date.today().isoformat(), "base": base},
            "topics": topic_names,
            "nodes": rows,
            "links": links,
        }


def write_graph(language, out_dir, code):
    data = language.payload()
    path = os.path.join(out_dir, code + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    meta = data["meta"]
    print(f"{code}: articles={meta['articles']} scanned={meta['scanned']} links={meta['links']} "
          f"size={os.path.getsize(path) / 1e6:.2f}MB")


def main():
    url_list, site_dir, out_dir = sys.argv[1:4]
    grouped = collections.defaultdict(list)
    with open(url_list, encoding="utf-8") as f:
        for line in f:
            found = split_url(line) if line.strip() else None
            if found and not HUB.match(found[1]):
                grouped[found[0]].append(found[1])

    os.makedirs(out_dir, exist_ok=True)

    english = Language(ENGLISH, grouped[ENGLISH])
    english.scan(site_dir, {})
    write_graph(english, out_dir, "en")

    amharic = Language(AMHARIC, grouped[AMHARIC])
    amharic.scan(site_dir, {s.lower(): s for s in english.slugs})
    inherited = amharic.inherit_from(english)
    print(f"amharic: matched to English={len(amharic.twin)} inherited links={inherited}")
    write_graph(amharic, out_dir, "amharic")


if __name__ == "__main__":
    main()
