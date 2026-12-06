"""Event taxonomy as data: families, impact kinds, scope parsing, event keys, legacy mapping and the Scout search plan.
Pure functions only (no database, no network) so every rule here is unit-tested. Values match docs/API_CONTRACT.md."""
import os
import re

FAMILIES = ("PORT_SHIPPING", "WEATHER_DISASTER", "TRADE_GEOPOLITICS", "LABOUR",
            "SUPPLIER_SPECIFIC", "MATERIALS_PRICE", "INFRASTRUCTURE", "HEALTH_SAFETY")
IMPACT_KINDS = ("DELAY", "SUPPLY_CUT", "BACKUP_WEAKENED", "COST", "QUALITY")
# Kinds for which no delay is invented and no RFQ is raised automatically (policy decision pending the Head of SCM).
NO_RFQ_KINDS = ("SUPPLY_CUT", "BACKUP_WEAKENED", "COST", "QUALITY")
REVIEW_KINDS = ("SUPPLY_CUT", "COST", "QUALITY")
SCOPE_KINDS = ("lane", "supplier", "category")

# One news sweep per family. {places} is replaced with the watchlist countries and ports (never hard-coded here).
FAMILY_SWEEPS = {
    "PORT_SHIPPING": "port congestion closure shipping container delay {places}",
    "WEATHER_DISASTER": "typhoon flood earthquake storm extreme weather {places}",
    "TRADE_GEOPOLITICS": "export ban tariff sanctions trade restriction blockade {places}",
    "LABOUR": "strike labour dispute walkout port workers factory {places}",
    "SUPPLIER_SPECIFIC": "factory fire shutdown bankruptcy force majeure supplier {places}",
    "MATERIALS_PRICE": "raw material shortage price surge commodity {places}",
    "INFRASTRUCTURE": "power outage rail road bridge highway customs system outage {places}",
    "HEALTH_SAFETY": "outbreak lockdown quarantine product recall safety {places}",
}

# SOP-SC-014 section 2 table (page 1): these types are L3 Critical regardless of the delay estimate.
L3_TYPE_PATTERN = re.compile(r"(?i)export[\s-]+ban|blockade|force[\s-]+majeure")

_LEGACY_KEYWORDS = (   # first match wins; order matters (weather before port, so 'typhoon - port closure' is weather)
    ("WEATHER_DISASTER", r"weather|typhoon|cyclone|hurricane|storm|flood|earthquake|tsunami|wildfire|drought|monsoon"),
    ("LABOUR", r"strike|labou?r|walkout|union|picket"),
    ("TRADE_GEOPOLITICS", r"geopolit|trade|export|import|tariff|sanction|embargo|blockade|war\b|conflict|customs duty"),
    ("SUPPLIER_SPECIFIC", r"supplier|factory|plant|fire|bankrupt|insolven|force majeure|shutdown|recall"),
    ("MATERIALS_PRICE", r"price|shortage|commodity|raw material|lithium|cobalt|copper|chip shortage"),
    ("INFRASTRUCTURE", r"infrastructure|power|grid|rail|road|bridge|highway|outage|canal"),
    ("HEALTH_SAFETY", r"pandemic|outbreak|health|lockdown|quarantine|safety|covid"),
    ("PORT_SHIPPING", r"port|congestion|closure|shipping|freight|container|vessel|terminal|logistic"),
)


def normalize_family(value: str | None) -> str | None:
    key = re.sub(r"[\s/-]+", "_", (value or "").strip().upper())
    return key if key in FAMILIES else None


def normalize_impact(value: str | None) -> str | None:
    key = re.sub(r"[\s/-]+", "_", (value or "").strip().upper())
    return key if key in IMPACT_KINDS else None


def infer_family(type_text: str) -> str | None:
    """Best-effort mapping of an old free-text 'Type:' to a family. None when nothing matches (shown as Unclassified)."""
    t = type_text or ""
    for fam, pat in _LEGACY_KEYWORDS:
        if re.search(pat, t, re.I):
            return fam
    return None


def forces_l3(text: str) -> bool:
    return bool(L3_TYPE_PATTERN.search(text or ""))


# ------------------------------------------------------------------ scope
def _split(value: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,/]", value or "") if x.strip()]


def parse_scope(line: str | None) -> dict:
    """'lane=Yantian, Shenzhen; suppliers=S401; categories=Battery' -> {lanes, supplier_ids, part_categories}.
    Raises ValueError with a message the Scout can act on."""
    out = {"lanes": [], "supplier_ids": [], "part_categories": []}
    for chunk in re.split(r"[;|]", line or ""):
        if not chunk.strip():
            continue
        if "=" not in chunk:
            raise ValueError(f"Scope part '{chunk.strip()}' must look like lane=..., suppliers=... or categories=...")
        key, val = chunk.split("=", 1)
        key = key.strip().lower()
        if key in ("lane", "lanes", "port", "ports", "region"):
            out["lanes"] += _split(val)
        elif key in ("supplier", "suppliers", "supplier_ids"):
            ids = [x.upper() for x in _split(val)]
            bad = [x for x in ids if not re.fullmatch(r"S\d{3}", x)]
            if bad:
                raise ValueError(f"Scope supplier id(s) {', '.join(bad)} are not like S101; use ERP supplier ids from the watchlist")
            out["supplier_ids"] += ids
        elif key in ("category", "categories", "part_category", "part_categories"):
            out["part_categories"] += _split(val)
        else:
            raise ValueError(f"Scope key '{key}' is unknown; use lane, suppliers or categories")
    for k in out:
        out[k] = list(dict.fromkeys(out[k]))
    if not any(out.values()):
        raise ValueError("Scope is empty; give at least one of lane=, suppliers= or categories=")
    return out


def scope_kind(scope: dict) -> str:
    """The headline kind shown in the UI: supplier ids win, then categories, then lanes."""
    if scope.get("supplier_ids"):
        return "supplier"
    if scope.get("part_categories") and not scope.get("lanes"):
        return "category"
    return "lane"


def scope_label(scope: dict) -> str:
    kind = scope_kind(scope)
    if kind == "supplier":
        return ", ".join(scope["supplier_ids"])
    if kind == "category":
        return ", ".join(scope["part_categories"]) + " parts"
    return ", ".join(scope["lanes"] or scope.get("part_categories", []))


def scope_payload(scope: dict) -> dict:
    """Shape of ActionPayload.scope (docs/API_CONTRACT.md)."""
    return {"kind": scope_kind(scope), "label": scope_label(scope), "supplier_ids": list(scope.get("supplier_ids", [])),
            "part_categories": list(scope.get("part_categories", [])), "lanes": list(scope.get("lanes", []))}


def canonical_scope(scope: dict) -> str:
    return ";".join(f"{k}:{','.join(sorted(x.lower() for x in scope.get(f, [])))}"
                    for k, f in (("lane", "lanes"), ("sup", "supplier_ids"), ("cat", "part_categories")))


def event_key(family: str | None, scope: dict, when) -> str:
    """Stable incident key for the two-source rule (SOP-SC-014 2.3): family + scope + date."""
    return f"{family or 'UNCLASSIFIED'}|{canonical_scope(scope)}|{when}"


# ------------------------------------------------------------------ Scout search plan (E3)
def max_searches() -> int:
    try:
        return max(1, int(os.getenv("SCOUT_MAX_SEARCHES", "14")))
    except ValueError:
        return 14


def build_search_plan(entities: list[dict], cap: int | None = None) -> list[dict]:
    """One sweep per family, then one query per supplier name and per part category (alternating so both are
    represented when the cap bites), capped at SCOUT_MAX_SEARCHES. entities: {supplier_id, supplier_name, country,
    port, role, categories[]}. Returns [{family, query, why}]."""
    cap = cap or max_searches()
    places = list(dict.fromkeys([e["country"] for e in entities if e.get("country")] +
                                [e["port"] for e in entities if e.get("port") and not str(e["port"]).startswith("Domestic")]))
    place_txt = " ".join(places[:8])
    plan = [{"family": f, "query": FAMILY_SWEEPS[f].format(places=place_txt).strip(), "why": "family sweep"} for f in FAMILIES]
    sups = [{"family": "SUPPLIER_SPECIFIC", "query": f"{e['supplier_name']} news", "why": f"supplier {e['supplier_id']}"}
            for e in sorted(entities, key=lambda e: (e.get("role") != "primary", e.get("supplier_id", "")))]
    cats = sorted({c for e in entities for c in e.get("categories", [])})
    cat_q = [{"family": "MATERIALS_PRICE", "query": f"{c} components supply shortage disruption", "why": f"part category {c}"} for c in cats]
    extras = []
    for i in range(max(len(sups), len(cat_q))):
        extras += [x for x in (sups[i:i + 1] + cat_q[i:i + 1])]
    return (plan + extras)[:cap]


def format_plan(plan: list[dict]) -> str:
    return "\n".join(f"{i}. family={p['family']} | query={p['query']}" for i, p in enumerate(plan, 1))
