"""JD scraping with Scrapling.

- StealthyFetcher for JS-heavy boards (LinkedIn, Indeed) that sit behind anti-bot walls.
- Spider subclass for concurrent crawling with robots.txt compliance.
- Dedupe by (title, company); hard cap of MAX_POSTINGS per run.

Scrapling imports are lazy so the rest of the package works without the
fetchers extra installed (offline mode / unit tests).
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import quote_plus

from .models import JobPosting

log = logging.getLogger(__name__)

MAX_POSTINGS = 12  # spec: cap at ~10-12 postings per run
STEALTHY_HOSTS = ("linkedin.com", "indeed.com", "glassdoor.com")


def build_search_urls(title: str, city: str) -> list[str]:
    """Search-result URLs for the same/similar title filtered by target city."""
    t, c = quote_plus(title), quote_plus(city)
    return [
        f"https://www.indeed.com/jobs?q={t}&l={c}",
        f"https://www.linkedin.com/jobs/search/?keywords={t}&location={c}",
        f"https://www.glassdoor.com/Job/jobs.htm?sc.keyword={t}&locKeyword={c}",
    ]


def _needs_stealth(url: str) -> bool:
    return any(h in url for h in STEALTHY_HOSTS)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_posting(url: str, body_text: str, source: str = "") -> JobPosting | None:
    """Heuristic extraction of title/company/location from a posting page's text.

    Site-specific CSS selectors go stale fast; a text-first heuristic plus the
    page <title> is more durable. Refine per-board selectors as needed.
    """
    text = _clean(body_text)
    if len(text) < 200:
        return None
    title = text.split(" - ")[0][:120]
    m = re.search(r"\bat\s+([A-Z][\w&., ]{2,60})", text)
    company = m.group(1).strip() if m else "Unknown"
    return JobPosting(title=title, company=company, location="", url=url,
                      description=text, source=source or url.split("/")[2])


class JobBoardSpider:
    """Concurrent crawler over search-result + posting pages.

    Wraps scrapling.spiders.Spider with:
      - robots_txt_obey=True (respects Disallow / Crawl-delay / Request-rate)
      - per-domain download delay + AutoThrottle
      - a hard posting cap and (title, company) dedupe
    """

    def __init__(self, start_urls: list[str], max_postings: int = MAX_POSTINGS):
        self.start_urls = start_urls
        self.max_postings = max_postings
        self.seen: set[tuple[str, str]] = set()
        self.postings: list[JobPosting] = []

    def run(self) -> list[JobPosting]:
        from scrapling.spiders import Spider, Response  # lazy: needs scrapling[fetchers]

        outer = self

        class _Spider(Spider):
            name = "parivartan-jd"
            start_urls = outer.start_urls
            concurrent_requests = 4
            download_delay = 1.0
            robots_txt_obey = True

            async def parse(self, response: Response):
                if len(outer.postings) >= outer.max_postings:
                    return
                posting = parse_posting(response.url, response.css("body ::text").getall().__str__())
                if posting and posting.dedupe_key not in outer.seen:
                    outer.seen.add(posting.dedupe_key)
                    outer.postings.append(posting)
                    yield {"url": posting.url, "title": posting.title}

        _Spider().start()
        return self.postings


def fetch_posting_stealthy(url: str) -> JobPosting | None:
    """Fetch one JS-heavy posting page under the radar with StealthyFetcher."""
    from scrapling.fetchers import StealthyFetcher  # lazy import

    StealthyFetcher.adaptive = True
    page = StealthyFetcher.fetch(url, headless=True, network_idle=True)
    return parse_posting(url, " ".join(page.css("body ::text").getall()))


def scrape_similar_jds(seed_title: str, city: str,
                       posting_urls: list[str] | None = None,
                       max_postings: int = MAX_POSTINGS,
                       progress_cb=None) -> list[JobPosting]:
    """Scrape up to `max_postings` postings for the same/similar title in `city`.

    Direct posting URLs go through StealthyFetcher when the host is JS-heavy,
    plain Fetcher otherwise; search pages go through the concurrent Spider.
    `progress_cb(found_count)` is called after each posting is collected.
    """
    postings: list[JobPosting] = []
    seen: set[tuple[str, str]] = set()

    def _add(p: JobPosting) -> None:
        seen.add(p.dedupe_key)
        postings.append(p)
        if progress_cb:
            progress_cb(len(postings))

    for url in posting_urls or []:
        if len(postings) >= max_postings:
            break
        try:
            p = (fetch_posting_stealthy(url) if _needs_stealth(url)
                 else _fetch_plain(url))
            if p and p.dedupe_key not in seen:
                _add(p)
        except Exception as exc:  # anti-bot, timeout, markup change
            log.warning("failed to fetch %s: %s", url, exc)

    if len(postings) < max_postings:
        spider = JobBoardSpider(build_search_urls(seed_title, city),
                                max_postings=max_postings - len(postings))
        for p in spider.run():
            if p.dedupe_key not in seen:
                _add(p)

    return postings[:max_postings]


def _fetch_plain(url: str) -> JobPosting | None:
    from scrapling.fetchers import Fetcher  # lazy import

    page = Fetcher.get(url, stealthy_headers=True)
    return parse_posting(url, " ".join(page.css("body ::text").getall()))


def load_offline_jds(directory: str | Path) -> list[JobPosting]:
    """Offline stand-in for scraping: one .txt file per JD (first line = 'Title | Company | Location')."""
    postings = []
    for path in sorted(Path(directory).glob("*.txt")):
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            continue
        header, _, body = lines[0].partition("\n")
        parts = [p.strip() for p in header.split("|")]
        title = parts[0] if parts else path.stem
        company = parts[1] if len(parts) > 1 else "Unknown"
        location = parts[2] if len(parts) > 2 else ""
        postings.append(JobPosting(title=title, company=company, location=location,
                                   url=f"offline://{path.name}", description=body.strip(),
                                   source="offline"))
    return postings
