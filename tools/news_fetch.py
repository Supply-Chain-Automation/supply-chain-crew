"""Real news scraping for the Disruption Desk (no model needed).

search(): Serper news when SERPER_API_KEY is set, otherwise DuckDuckGo news. Every hit is filtered for recency and for
relevance (it must mention the entity we care about), de-duplicated, and then its page is fetched so the excerpt is the
article's own text, not just the search snippet.
confirmation(): SOP-SC-014 2.3 - an event counts as confirmed only when two independent outlets report it.

Results are cached on disk (.cache/news_cache.json) so the API stays fast; pass refresh=True to scrape again."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import httpx

CACHE_FILE = Path(os.getenv("NEWS_CACHE_FILE", Path(__file__).resolve().parent.parent / ".cache" / "news_cache.json"))
CACHE_TTL_S = int(os.getenv("NEWS_CACHE_TTL_S", 6 * 3600))
UA = "Mozilla/5.0 (compatible; DisruptionDeskBot/1.0)"
_NOISE = re.compile(r"(?i)(subscribe|subscription|premium stories|sign up|sign in|log in|cookie|advertisement|newsletter|all rights reserved|"
                    r"read more|click here|javascript|unlock these|enable js|paywall|made us think you were a bot|verify you are human|access denied)")


def clean(text) -> str:
    """Search engines sometimes return mangled characters; drop them and collapse whitespace."""
    t = str(text or "").replace("�", "'")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


# ------------------------------------------------------------------ pure helpers (unit-tested)
def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def parse_date(value) -> datetime | None:
    if not value:
        return None
    s = str(value).strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def age_days(published, now: datetime | None = None) -> float | None:
    d = parse_date(published)
    if not d:
        return None
    return ((now or datetime.now(timezone.utc)) - d).total_seconds() / 86400


def relevance(title: str, snippet: str, must_any: list[str], boost: list[str] | None = None) -> int:
    """0 = off-topic. Needs at least one `must_any` term in the title or snippet; boost terms (event words) add weight."""
    text = f"{title} {snippet}".lower()
    hit = [t for t in must_any if t.lower() in text]
    ev = [t for t in (boost or []) if t.lower() in text]
    if not hit or (boost and not ev):      # needs the place/entity AND an event word
        return 0
    return 2 * sum(1 for t in hit if t.lower() in title.lower()) + len(hit) + len(ev)


def pick(items: list[dict], must_any: list[str], boost: list[str] | None = None, max_age_days: float = 120,
         limit: int = 6, now: datetime | None = None) -> list[dict]:
    seen_url, seen_title, out = set(), set(), []
    for it in items:
        url = str(it.get("url") or "").strip()
        title = clean(it.get("title"))
        it = {**it, "title": title, "snippet": clean(it.get("snippet"))}
        if not re.match(r"^https?://", url) or url in seen_url:
            continue
        key = re.sub(r"\W+", " ", title.lower()).strip()[:60]
        if key in seen_title:
            continue
        age = age_days(it.get("date"), now)
        if age is None or age > max_age_days or age < -1:
            continue
        score = relevance(title, str(it.get("snippet") or ""), must_any, boost)
        if score <= 0:
            continue
        seen_url.add(url); seen_title.add(key)
        out.append({**it, "score": score, "age_days": round(age, 1)})
    out.sort(key=lambda x: (-x["score"], x["age_days"]))
    return out[:limit]


def confirmation(items: list[dict]) -> dict:
    """SOP-SC-014 2.3: confirmed = two independent outlets (different domains)."""
    outlets = sorted({domain_of(i["url"]) for i in items})
    return {"outlets": len(outlets), "confirmed": len(outlets) >= 2,
            "note": ("Confirmed: reported by %d independent outlets (SOP-SC-014 2.3)." % len(outlets)) if len(outlets) >= 2
            else "Unconfirmed: fewer than two independent outlets (SOP-SC-014 2.3)."}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.paras, self._p, self._skip, self._in_p = {}, [], [], 0, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            k = (a.get("property") or a.get("name") or "").lower()
            if k in ("og:description", "description", "twitter:description", "og:title") and a.get("content"):
                self.meta.setdefault(k, a["content"])
        elif tag in ("script", "style", "noscript", "nav", "footer", "header", "aside", "form"):
            self._skip += 1
        elif tag == "p" and not self._skip:
            self._in_p, self._p = True, []

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "nav", "footer", "header", "aside", "form") and self._skip:
            self._skip -= 1
        elif tag == "p" and self._in_p:
            t = re.sub(r"\s+", " ", "".join(self._p)).strip()
            if len(t) > 60 and not _NOISE.search(t):
                self.paras.append(t)
            self._in_p = False

    def handle_data(self, data):
        if self._in_p and not self._skip:
            self._p.append(data)


def extract_excerpt(page_html: str, limit: int = 420) -> str:
    """The article's own words: first real paragraphs, else the page's description meta tag."""
    p = _Text()
    try:
        p.feed(page_html)
    except Exception:
        pass
    body = " ".join(p.paras[:3]).strip()
    if len(body) < 120:
        body = html.unescape(p.meta.get("og:description") or p.meta.get("description") or p.meta.get("twitter:description") or body)
    body = clean(body)
    if _NOISE.search(body):
        return ""
    if len(body) > limit:
        body = body[:limit].rsplit(" ", 1)[0] + "..."
    return body


# ------------------------------------------------------------------ network
def _cache() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text("utf8"))
    except Exception:
        return {}


def _save(c: dict) -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(c, ensure_ascii=False), "utf8")
    except Exception:
        pass


def _raw_search(query: str) -> tuple[list[dict], str]:
    """-> (normalised hits, method)."""
    if os.getenv("SERPER_API_KEY"):
        try:
            r = httpx.post("https://google.serper.dev/news", json={"q": query, "num": 10},
                           headers={"X-API-KEY": os.environ["SERPER_API_KEY"]}, timeout=15)
            r.raise_for_status()
            out = []
            for n in r.json().get("news", []):
                out.append({"title": n.get("title"), "url": n.get("link"), "snippet": n.get("snippet"),
                            "outlet": n.get("source"), "date": _serper_date(n.get("date"))})
            return out, "serper"
        except Exception:
            pass
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
        res = list(DDGS().news(query, max_results=15)) or []
    except Exception:
        return [], "duckduckgo"
    return [{"title": x.get("title"), "url": x.get("url"), "snippet": x.get("body"), "outlet": x.get("source"),
             "date": x.get("date")} for x in res], "duckduckgo"


def _serper_date(s) -> str | None:
    """Serper gives '3 days ago' style dates; turn them into ISO."""
    if not s:
        return None
    m = re.match(r"(\d+)\s+(minute|hour|day|week|month)s?\s+ago", str(s).lower())
    if not m:
        return parse_date(s) and str(s)
    n, unit = int(m.group(1)), m.group(2)
    secs = {"minute": 60, "hour": 3600, "day": 86400, "week": 604800, "month": 2592000}[unit] * n
    return datetime.fromtimestamp(time.time() - secs, timezone.utc).isoformat()


def read_article(url: str, timeout: float = 8) -> str:
    """Fetch the page and return its first paragraphs. Empty string when the site blocks or times out."""
    try:
        r = httpx.get(url, headers={"User-Agent": UA, "Accept": "text/html"}, timeout=timeout, follow_redirects=True)
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", "html"):
            return ""
        return extract_excerpt(r.text[:600_000])
    except Exception:
        return ""


def gather(queries: list[str], must_any: list[str], boost: list[str] | None = None, max_age_days: float = 120,
           limit: int = 5, read_pages: bool = True, refresh: bool = False) -> dict:
    """Scrape for one event. Returns {items, confirmation, method, scraped_at, queries, cached}."""
    key = hashlib.sha1(json.dumps([queries, must_any, boost, max_age_days, limit], sort_keys=True).encode()).hexdigest()[:16]
    cache = _cache()
    hit = cache.get(key)
    if hit and not refresh and time.time() - hit["at"] < CACHE_TTL_S:
        return {**hit["data"], "cached": True}
    raw, method = [], "duckduckgo"
    for q in queries:
        found, method = _raw_search(q)
        raw += found
        time.sleep(0.6)
    items = pick(raw, must_any, boost, max_age_days, limit)
    for it in items:
        excerpt = read_article(it["url"]) if read_pages else ""
        it["article_read"] = bool(excerpt)
        it["excerpt"] = excerpt or clean(it.get("snippet"))
        it["domain"] = domain_of(it["url"])
        it["outlet"] = clean(it.get("outlet") or it["domain"]).split(" via ")[0]
    data = {"items": [{k: it.get(k) for k in ("title", "url", "domain", "outlet", "date", "age_days", "excerpt", "article_read")}
                      for it in items],
            "confirmation": confirmation(items), "method": method, "queries": queries,
            "scraped_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if items:
        cache[key] = {"at": time.time(), "data": data}
        _save(cache)
    return {**data, "cached": False}
