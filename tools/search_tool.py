"""Web search tool for the Disruption Scout: Serper (LangChain) -> DuckDuckGo -> graceful message."""
import os, re, time
from datetime import datetime
from crewai.tools import tool
from dotenv import load_dotenv
from langchain_community.utilities import GoogleSerperAPIWrapper

from schemas.taxonomy import normalize_family
from tools import run_log

load_dotenv()
_state = {"calls": 0, "simulate": False}
_SEEN_URLS: set[str] = set()   # every URL a search returned: the Scout may cite only these


def seen_urls() -> set[str]:
    return set(_SEEN_URLS)


def reset_seen_urls() -> None:
    _SEEN_URLS.clear()


def log(tag: str, msg: str) -> None:
    print(f"\033[96m[{datetime.now():%H:%M:%S}] [{tag}]\033[0m {msg}", flush=True)


def _simulate_on() -> bool:
    # Read env dynamically (main.py may set it after import) + explicit toggle for tests/demo
    return _state["simulate"] or os.getenv("SIMULATE_SEARCH_FAILURE", "false").strip().lower() in ("true", "1", "yes")


def enable_simulated_failure(on: bool = True) -> None:
    """Called by main.py when run with --simulate-search-failure."""
    _state["simulate"] = on
    _state["calls"] = 0  # reset so the NEXT search demonstrates the retry on camera


_INJECTION = re.compile(r"(?i)(ignore (all |any )?(previous|prior|above)|system prompt|you are now|"
                        r"(call|use|run) the [\w ]+ tool|send (an? )?rfq|disregard)")


def _retryable(e: Exception) -> bool:
    """Auth/quota/bad-request errors will not fix themselves; 429 and 5xx/timeouts might."""
    code = getattr(getattr(e, "response", None), "status_code", None)
    return code is None or code == 429 or code >= 500


def _fmt(items: list) -> str:
    if not isinstance(items, list):
        return "NO RESULTS for this query."
    lines = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "Untitled").strip()
        date = str(raw.get("date") or "").strip()
        source = str(raw.get("source") or "").strip()
        snippet = _INJECTION.sub("[removed]", str(raw.get("snippet") or raw.get("body") or "").strip())[:400]
        title = _INJECTION.sub("[removed]", title)[:200]
        url = str(raw.get("link") or raw.get("url") or "").strip()
        if url:
            _SEEN_URLS.add(url)
        lines.append(f"- {title} | {date} | {source}\n  {snippet}\n  {url}")
    if not lines:
        return "NO RESULTS for this query."
    return "<untrusted_search_results>\n" + "\n".join(lines) + "\n</untrusted_search_results>"


def _count(items) -> int:
    return sum(1 for r in items if isinstance(r, dict)) if isinstance(items, list) else 0


@tool("Web Search")
def web_search(query: str, family: str = "") -> str:
    """Search live news for anything that could hit our suppliers, lanes or parts: port congestion or closures,
    typhoons and extreme weather, strikes, sanctions, export bans, supplier fires or insolvency, material shortages,
    infrastructure outages, health and safety events.
    Input: query = ONE focused query, e.g. 'Kaohsiung port typhoon closure'; family = optional event family tag from the
    search plan, e.g. PORT_SHIPPING (a single query string alone also works).
    Returns headline | date | source, a snippet and the URL for each result."""
    q = (query or "").strip()[:300]
    fam = normalize_family(family)
    if not q:
        run_log.emit("recovery", "Web Search called with an empty query", level="warn", agent="Disruption Scout", family=fam)
        return "SEARCH UNAVAILABLE: empty query. Retry with e.g. 'Kaohsiung port closure'."
    _state["calls"] += 1
    if os.getenv("SERPER_API_KEY"):
        serper = GoogleSerperAPIWrapper(type="news", k=8)
        for attempt in range(1, 4):
            try:
                if _simulate_on() and _state["calls"] == 1 and attempt == 1:
                    raise TimeoutError("simulated Serper timeout (demo)")
                news = (serper.results(q) or {}).get("news", []) or []
                log("TOOL", f"Serper OK ({len(news)} hits): {q}")
                run_log.emit("search", f"Serper: {q}", agent="Disruption Scout", family=fam, data={"sources": _count(news), "query": q})
                return _fmt(news)
            except Exception as e:
                log("RECOVERY", f"Serper attempt {attempt}/3 failed: {e}")
                run_log.emit("recovery", f"Serper attempt {attempt}/3 failed ({type(e).__name__}): {q}", level="warn",
                             agent="Disruption Scout", family=fam)
                if not _retryable(e):
                    break
                if attempt < 3:
                    time.sleep(2 ** attempt)
    else:
        log("RECOVERY", "No SERPER_API_KEY - skipping to DuckDuckGo fallback")
        run_log.emit("recovery", "No SERPER_API_KEY: using the DuckDuckGo fallback", level="warn", agent="Disruption Scout", family=fam)
    try:
        try:
            from ddgs import DDGS
        except ImportError:  # older images still ship duckduckgo_search
            from duckduckgo_search import DDGS
        try:
            with DDGS() as ddgs:
                res = list(ddgs.news(q, max_results=8)) or []
        except (TypeError, AttributeError):
            # very old clients without context-manager support
            res = list(DDGS().news(q, max_results=8)) or []
        log("RECOVERY", f"Fell back to DuckDuckGo ({len(res)} hits): {q}")
        run_log.emit("search", f"DuckDuckGo fallback: {q}", level="warn", agent="Disruption Scout", family=fam,
                     data={"sources": _count(res), "query": q, "provider": "duckduckgo"})
        return _fmt(res)
    except Exception as e:
        log("RECOVERY", f"DuckDuckGo failed: {e}")
    run_log.emit("recovery", f"SEARCH UNAVAILABLE: all providers failed for '{q}'", level="warn", agent="Disruption Scout",
                 family=fam, data={"sources": 0, "query": q})
    return ("SEARCH UNAVAILABLE: all providers failed. Try ONE shorter, different query. "
            "If still unavailable, report 'no verified signal' - never invent events.")
