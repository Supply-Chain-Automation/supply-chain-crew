"""Unit tests for tools/news_fetch.py (no network calls)."""
from datetime import datetime, timedelta, timezone

from tools import news_fetch as nf

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def test_clean_and_domain_of():
    assert nf.domain_of("https://www.reuters.com/world/a") == "reuters.com"
    assert nf.domain_of("https://apnews.com/article/1") == "apnews.com"
    assert nf.clean("Taiwan\ufffds   port\n\n&amp; shipping") == "Taiwan's port & shipping"


def test_relevance_requires_entity_and_event_word():
    assert nf.relevance("Chennai traffic jam", "Roads busy", ["chennai"], ["port", "cyclone"]) == 0
    assert nf.relevance("Typhoon hits Japan", "Shipping halted", ["taiwan", "kaohsiung"], ["typhoon", "port"]) == 0
    score = nf.relevance("Typhoon shuts Kaohsiung port", "Shipping delayed", ["taiwan", "kaohsiung"], ["typhoon", "port"])
    assert score > 0


def test_pick_filters_stale_offtopic_and_deduplicates():
    recent = (NOW - timedelta(days=3)).isoformat()
    older = (NOW - timedelta(days=10)).isoformat()
    stale = (NOW - timedelta(days=200)).isoformat()
    hits = [
        {"title": "Old typhoon", "url": "https://a.com/old", "date": stale, "snippet": "Kaohsiung port typhoon"},
        {"title": "Kaohsiung port typhoon closure", "url": "https://a.com/1", "date": older, "snippet": "Taiwan port closed"},
        {"title": "Kaohsiung port typhoon closure!", "url": "https://b.com/dup", "date": recent, "snippet": "Taiwan port closed"},
        {"title": "Kaohsiung typhoon halts shipping at port", "url": "https://c.com/2", "date": recent, "snippet": "Kaohsiung port shut"},
        {"title": "Bad scheme", "url": "javascript:alert(1)", "date": recent, "snippet": "Kaohsiung port"},
    ]
    picked = nf.pick(hits, ["kaohsiung", "taiwan"], ["typhoon", "port"], max_age_days=30, limit=5, now=NOW)
    assert [p["url"] for p in picked] == ["https://a.com/1", "https://c.com/2"]
    assert picked[0]["age_days"] == 10.0 and picked[1]["age_days"] == 3.0


def test_confirmation_checks_independent_outlets():
    one = nf.confirmation([{"url": "https://www.reuters.com/a"}, {"url": "https://reuters.com/b"}])
    assert one["outlets"] == 1 and one["confirmed"] is False
    two = nf.confirmation([{"url": "https://www.reuters.com/a"}, {"url": "https://apnews.com/b"}])
    assert two["outlets"] == 2 and two["confirmed"] is True and "SOP-SC-014 2.3" in two["note"]


def test_extract_excerpt_reads_article_paragraphs_and_skips_noise():
    html_page = """
    <html><head><meta property="og:description" content="Fallback meta summary." /></head>
    <body>
      <nav><p>Navigation links that should be ignored even if long enough to pass length checks.</p></nav>
      <p>Subscribe now to unlock these premium stories and read all our exclusive articles.</p>
      <p>Port authorities in Kaohsiung suspended container vessel operations on Tuesday as typhoon winds strengthened across southern Taiwan.</p>
      <p>Shipping lines warned that feeder schedules to regional hubs could slip by one to two weeks while berths clear the backlog.</p>
    </body></html>"""
    ex = nf.extract_excerpt(html_page)
    assert "Kaohsiung suspended container vessel operations" in ex
    assert "Subscribe" not in ex and "Navigation" not in ex

    paywall_html = '<html><head><meta name="description" content="Subscribe to continue reading." /></head></html>'
    assert nf.extract_excerpt(paywall_html) == ""
