"""Pure rules for the Disruption Desk: no database, no web framework. Everything here is unit-tested without Postgres.
Numbers come from schemas/policy_constants.py; ERP values are passed in."""
from __future__ import annotations

import math
import re
from urllib.parse import urlparse
from datetime import datetime, timezone

from schemas.policy_constants import APPROVAL_LADDER, BUFFER_DAYS, QTY_UPLIFT

RUN_ROLES = {"analyst", "admin"}
DECIDE_ROLES = {"ops_manager", "head_scm", "cfo"}
REMIND_ROLES = {"analyst", "admin", "ops_manager", "head_scm", "cfo"}
ADMIN_ROLES = {"admin"}
AUDIT_ROLES = {"analyst", "head_scm", "cfo", "admin", "auditor"}
OPEN_APPROVAL = ("PENDING", "ESCALATED", "HELD")          # states in which approval_decide() still accepts a decision
FAMILIES = ("PORT_SHIPPING", "WEATHER_DISASTER", "TRADE_GEOPOLITICS", "LABOUR", "SUPPLIER_SPECIFIC",
            "MATERIALS_PRICE", "INFRASTRUCTURE", "HEALTH_SAFETY")
IMPACT_KINDS = ("DELAY", "SUPPLY_CUT", "BACKUP_WEAKENED", "COST", "QUALITY")
SCOPE_KINDS = ("lane", "supplier", "category")
SOFT_STATUS_HINTS = ("UNCONFIRMED", "ANALYST_REVIEW", "BACKUP_WEAKENED")
ACTIVE_EXCLUDED = ("NO_ACTION", "REJECTED", "APPROVED_RELEASED", "REJECTED_BY_WORKFLOW")
AWAITING = ("WAITING_APPROVAL", "ESCALATED", "HELD")


def iso(ts) -> str | None:
    if ts is None:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def rank_of(level: str | None) -> int | None:
    return APPROVAL_LADDER.index(level) + 1 if level in APPROVAL_LADDER else None


# ------------------------------------------------------------------ SOP-SC-014 3.2 / 3.3 arithmetic
def part_math(delay_days: int | None, cover: float, daily: int, moq: int | None) -> dict:
    """gap = delay + 5 - cover; shortfall = max(0, gap) x daily; qty = ceil(shortfall x 1.2 / MOQ) x MOQ."""
    if delay_days is None:
        return {"gap_days": None, "shortfall_units": None, "rfq_qty": None,
                "formula": "No active delay recorded for this part."}
    gap = round(delay_days + BUFFER_DAYS - cover, 4)
    short_raw = max(0.0, delay_days + BUFFER_DAYS - cover) * daily
    shortfall = math.ceil(round(short_raw, 6))
    qty = math.ceil(short_raw * QTY_UPLIFT / moq) * moq if (moq and short_raw > 0) else None
    base = f"gap = {delay_days} + {BUFFER_DAYS} - {cover:g} = {gap:g} d"
    if gap <= 0:
        return {"gap_days": gap, "shortfall_units": 0, "rfq_qty": None,
                "formula": f"{base}: cover outlasts the delay plus the buffer, so no shortfall."}
    f = f"{base}; shortfall = {gap:g} x {daily:,} = {shortfall:,} units"
    if qty is not None:
        f += f"; qty = ceil({shortfall:,} x {QTY_UPLIFT:g} / {moq:,}) x {moq:,} = {qty:,}"
    return {"gap_days": gap, "shortfall_units": shortfall, "rfq_qty": qty, "formula": f}


_CLAUSE = re.compile(r"SOP-SC-0\d\d\s+(?:section\s+)?(\d+(?:\.\d+)?)", re.I)


def part_clauses(rfq: dict | None, gap_days: float | None, stockout_gap: bool, notified: bool) -> list[str]:
    out = ["SOP-SC-014 3.2"]
    if gap_days is not None and gap_days > 0:
        out.append("SOP-SC-014 3.3")
    if rfq:
        out += [f"SOP-SC-014 {m}" for m in _CLAUSE.findall(rfq.get("justification", ""))]
    if stockout_gap:
        out.append("SOP-SC-014 4.7")
    if notified:
        out.append("SOP-SC-014 4.5")
    seen = []
    for c in out:
        if c not in seen:
            seen.append(c)
    return seen


def build_part_row(erp_part: dict | None, payload_part: dict, delay_days: int | None, rfq: dict | None, moq: int | None,
                   eligible_backups: int, matched_by: str, stockout_gap: bool = False, notified: bool = False) -> dict:
    """One PartRow. `erp_part` is the live ERP row {part_id, part_name, is_critical, on_hand, daily}; None when the payload names a
    part the ERP does not know (erp_matched false, nothing is invented). `payload_part` is the crew's affected_parts entry."""
    pid = payload_part.get("part_id") or (erp_part or {}).get("part_id")
    if erp_part:
        daily = int(erp_part["daily"])
        cover = erp_part["on_hand"] / daily
        m = part_math(delay_days, cover, daily, moq)
        claimed = payload_part.get("shortfall_units")
        matched = abs(float(payload_part.get("days_of_cover", cover)) - cover) < 0.1 and \
            (claimed is None or m["shortfall_units"] is None or abs(int(claimed) - m["shortfall_units"]) <= max(1, 0.01 * m["shortfall_units"]))
        name, critical = erp_part["part_name"], bool(erp_part["is_critical"])
    else:
        cover, daily, matched = float(payload_part.get("days_of_cover", 0) or 0), 0, False
        m = {"gap_days": None, "shortfall_units": None, "rfq_qty": None, "formula": "Part not found in the ERP."}
        name, critical = payload_part.get("part_name", pid), False
    gap = m["gap_days"]
    if rfq:
        action = "RFQ"
    elif not matched:
        action = "REVIEW"
    elif gap is not None and gap > 0:
        action = "REVIEW"                       # a shortfall with no RFQ line: a person must look (capacity, AVL sign-off)
    elif delay_days is not None:
        action = "WATCH"
    else:
        action = "NONE"
    return {"part_id": pid, "part_name": name, "is_critical": critical, "days_of_cover": round(cover, 4),
            "daily_consumption": daily, "delay_days": delay_days, "buffer_days": BUFFER_DAYS, "gap_days": gap,
            "shortfall_units": m["shortfall_units"], "rfq_qty": m["rfq_qty"] if rfq or action == "REVIEW" else None,
            "supplier_id": rfq["supplier_id"] if rfq else None, "matched_by": matched_by,
            "eligible_backups": eligible_backups, "action": action, "formula": m["formula"],
            "clauses": part_clauses(rfq, gap, stockout_gap, notified), "erp_matched": matched}


# ------------------------------------------------------------------ event status (database states -> contract event_status)
def event_status(delivery_status: str, approval_status: str | None, released_at, action_type: str,
                 impact_kind: str | None = None, hint: str | None = None) -> str:
    if action_type != "RFQ" or approval_status is None:
        if delivery_status == "PENDING":
            return "RECORDING"
        if delivery_status == "QUEUED":
            return "QUEUED"
        if delivery_status == "DEAD":
            return "DEAD"
        if delivery_status == "REJECTED":
            return "REJECTED_BY_WORKFLOW"
        if hint in SOFT_STATUS_HINTS:
            return hint
        return "BACKUP_WEAKENED" if impact_kind == "BACKUP_WEAKENED" else "NO_ACTION"
    if approval_status == "APPROVED":
        return "APPROVED_RELEASED" if released_at else "APPROVED_RELEASE_PENDING"
    if approval_status == "REJECTED":
        return "REJECTED"
    if delivery_status == "DEAD":
        return "DEAD"
    if delivery_status == "REJECTED":
        return "REJECTED_BY_WORKFLOW"
    if delivery_status == "PENDING":
        return "RECORDING"
    if delivery_status == "QUEUED":
        return "QUEUED"
    return {"PENDING": "WAITING_APPROVAL", "ESCALATED": "ESCALATED", "HELD": "HELD"}[approval_status]


def next_step(approval_status: str, current_rank: int, released_at) -> str:
    if approval_status in ("PENDING", "ESCALATED"):
        if current_rank < len(APPROVAL_LADDER):
            return f"then escalates to {APPROVAL_LADDER[current_rank]}"
        return "then held for a human decision (nothing is released automatically)"
    if approval_status == "HELD":
        return "held: a person must decide; nothing is released automatically"
    if approval_status == "APPROVED":
        return "RFQ documents released to suppliers" if released_at else "approved; release to suppliers is pending"
    return "closed: no RFQs are sent"


def can_decide(role: str, approver_level: str | None, required_level: str | None, approval_status: str | None,
               delivery_status: str | None) -> tuple[bool, str | None]:
    """UI hint only: approval_decide() in the database is the final authority and is always called."""
    if approval_status is None:
        return False, "This record has no approval step."
    if approval_status not in OPEN_APPROVAL:
        return False, f"Already {approval_status.lower()}."
    if role not in DECIDE_ROLES or not approver_level:
        return False, "Your role cannot decide approvals."
    if delivery_status != "DELIVERED":
        return False, "The workflow has not confirmed delivery of this record yet."
    mine, need = rank_of(approver_level), rank_of(required_level)
    if mine is None or need is None or mine < need:
        return False, f"Needs {required_level} or higher; you are {approver_level}."
    return True, None


# ------------------------------------------------------------------ event summary and text
def _first_sentence(text: str, limit: int = 90) -> str:
    t = re.split(r"(?<=[.!?])\s", (text or "").strip(), maxsplit=1)[0]
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def clean_scope(scope) -> dict | None:
    if isinstance(scope, dict) and scope.get("kind") in SCOPE_KINDS and scope.get("label"):
        return {"kind": scope["kind"], "label": str(scope["label"])}
    return None


def news_from_payload(p: dict) -> dict | None:
    """The news behind an event: what happened, where, and the stories the Scout read. None when the record carries none.
    Records made by the scraper carry `news_items` (title, outlet, date, excerpt); older ones only carry bare URLs."""
    text = str(p.get("disruption_summary") or "").strip()
    sources, seen = [], set()
    for it in p.get("news_items") or []:
        u = str(it.get("url") or "")
        if re.match(r"^https?://", u, re.I) and u not in seen:
            seen.add(u)
            host = urlparse(u).netloc.lower().split(":")[0]
            sources.append({"url": u, "domain": it.get("domain") or (host[4:] if host.startswith("www.") else host),
                            "title": it.get("title"), "outlet": it.get("outlet") or None, "date": it.get("date"),
                            "age_days": it.get("age_days"), "excerpt": it.get("excerpt") or None})
    for u in p.get("sources") or []:
        u = str(u)
        if re.match(r"^https?://", u, re.I) and u not in seen:
            seen.add(u)
            host = urlparse(u).netloc.lower().split(":")[0]
            sources.append({"url": u, "domain": host[4:] if host.startswith("www.") else host})
    if not text and not sources:
        return None
    loc = str(p.get("disruption_location") or "").strip()
    out: dict = {"summary": text, "location": loc or None, "sources": sources}
    meta = p.get("news_meta") if isinstance(p.get("news_meta"), dict) else {}
    if meta:
        out.update({"scraped_at": meta.get("scraped_at"), "method": meta.get("method"),
                    "outlets": meta.get("outlets"), "confirmed": meta.get("confirmed")})
    return out


def inr_words(v: float | None) -> str:
    """INR in the units people say aloud: 'Rs 36.2 lakh', 'Rs 1.33 crore'."""
    if v is None:
        return "n/a"
    v = float(v)
    if v >= 10_000_000:
        return f"Rs {v / 10_000_000:.2f} crore"
    if v >= 100_000:
        return f"Rs {v / 100_000:.1f} lakh"
    return f"Rs {v:,.0f}"


def derive_title(p: dict, total_inr: float = 0.0, action_type: str = "") -> str:
    """A readable name: the saved title, else the scope + the worst-hit part, else (for bare test records) an honest label."""
    if p.get("title"):
        return str(p["title"])
    scope = clean_scope(p.get("scope"))
    parts = p.get("affected_parts") or []
    if scope and parts:
        worst = min(parts, key=lambda a: a.get("days_of_cover") if a.get("days_of_cover") is not None else 1e9)
        part_lbl = worst.get("part_name") or worst.get("part_id")
        cover = worst.get("days_of_cover")
        if part_lbl and cover is not None:
            return f"{scope['label']}: {part_lbl} at {float(cover):g} days of cover"
    if p.get("disruption_summary"):
        return _first_sentence(p["disruption_summary"])
    if not parts and not p.get("disruption_location"):
        return f"Test record: {action_type or 'RFQ'} of {inr_words(total_inr)}, no event details saved"
    return str(p.get("event_id") or "Untitled event")


def impact_line(p: dict) -> str | None:
    """One line for the list: the tightest part, in days, no jargon."""
    parts = p.get("affected_parts") or []
    delays = [a.get("projected_delay_days") for a in parts if isinstance(a.get("projected_delay_days"), int)]
    if not parts:
        return None
    worst = min(parts, key=lambda a: a.get("days_of_cover") if a.get("days_of_cover") is not None else 1e9)
    d = max(delays) if delays else 0
    if worst.get("days_of_cover") is None:
        return f"{len(parts)} part(s) exposed, worst-case delay {d} days." if d > 0 else f"{len(parts)} part(s) exposed."
    part_lbl = worst.get("part_name") or worst.get("part_id") or "Affected part"
    cover = float(worst["days_of_cover"])
    if d <= 0:
        return f"{len(parts)} part(s) exposed, no delay estimated. Tightest: {part_lbl} with {cover:g} days of stock."
    need = d + BUFFER_DAYS
    if cover >= need:
        return f"{part_lbl} has {cover:g} days of stock; the delay needs {need}. Covered."
    return f"{part_lbl} has {cover:g} days of stock but the delay needs {need}: {need - cover:g} days short."


def story_from_event(summary: dict, parts: list[dict], rfqs: list[dict], approval: dict | None, p: dict) -> dict:
    """Plain-language story for one event: what happened, what it does to us, what we do, who decides, and what each number
    on the screen means. Built only from saved data and the ERP-checked part rows; nothing is invented."""
    news = summary.get("news") or {}
    srcs = news.get("sources") or []
    top = next((x for x in srcs if x.get("title")), None)
    steps = []
    # 1. what happened
    if top:
        when = f", {int(top['age_days'])} days ago" if top.get("age_days") is not None else ""
        t = f"{top.get('outlet') or top['domain']} reported{when}: \"{top['title']}\"."
        if len(srcs) > 1:
            t += f" {len(srcs)} stories were read"
            t += f" from {news['outlets']} independent outlets" if news.get("outlets") else ""
            t += " (" + ("confirmed under SOP-SC-014 2.3" if news.get("confirmed") else "not yet confirmed: SOP-SC-014 2.3 needs two outlets") + ")."
    else:
        t = news.get("summary") or "No news text was saved with this record."
    steps.append({"k": "What happened", "t": t})
    # 2. what it does to us
    delay = summary.get("worst_case_delay_days")
    short = [x for x in parts if (x.get("gap_days") or 0) > 0]
    covered = [x for x in parts if x.get("gap_days") is not None and x["gap_days"] <= 0]
    if not parts:
        t = "No ERP part is tied to this record."
    elif delay:
        t = f"We assume a worst-case delay of {delay} days (our planning estimate, taken from the upper end of the range as SOP-SC-014 2.2 requires). " \
            f"Policy keeps {BUFFER_DAYS} days of buffer, so each part must last {delay + BUFFER_DAYS} days. "
        if short:
            w = max(short, key=lambda x: x["gap_days"])
            su = f"{w['shortfall_units']:,}" if w.get("shortfall_units") is not None else "n/a"
            dc = f"{w['daily_consumption']:,}" if w.get("daily_consumption") else "n/a"
            t += f"{len(short)} of {len(parts)} parts will not: {w['part_name']} has {w['days_of_cover']:g} days, {w['gap_days']:g} days short, " \
                 f"about {su} units at {dc} a day. "
        if covered:
            t += f"{len(covered)} part(s) have enough stock and need nothing."
    else:
        t = f"{len(parts)} part(s) are exposed, but no delay is estimated, so no stock gap can be computed. This is a watch item, not a buy."
    steps.append({"k": "What it does to us", "t": t})
    # 3. what we are doing
    if rfqs:
        lines = [f"{r['part_id']} {r['quantity']:,} units from {r['supplier_name']} ({inr_words(r['est_value_inr'])})" for r in rfqs]
        t = f"{len(rfqs)} quote request(s) drafted: " + "; ".join(lines) + ". Each quantity is the shortfall plus 20% safety uplift, rounded up to the supplier's minimum order. Nothing is sent until a person approves."
    else:
        acts = p.get("contingency_actions") or []
        t = ("No purchase: " + ("; ".join(a.rstrip(".") for a in acts[:2]) + ".") if acts else "No purchase is proposed.")
    steps.append({"k": "What we are doing", "t": t})
    # 4. who decides
    if approval:
        t = f"{approval['required_level']} must decide, because the total is {inr_words(summary['total_inr'])}. " \
            f"The window is {approval['window_hours']:g} hours; if nobody decides it escalates one level and is never released automatically."
    else:
        t = "No approval step: nothing is purchased, so a person only reviews the record."
    steps.append({"k": "Who decides", "t": t})
    # what the numbers mean
    nums = []
    if delay is not None:
        nums.append({"label": f"{delay} days", "plain": "Worst-case delay we planned for. It is our estimate, not a figure from the article."})
    if parts:
        nums.append({"label": f"{len(short)} of {len(parts)} parts short", "plain": "Parts whose stock will run out before the delay plus 5 days of buffer."})
    if rfqs:
        nums.append({"label": inr_words(summary["total_inr"]),
                     "plain": f"Sum of quantity x unit price over {len(rfqs)} quote request(s). Up to Rs 25 lakh the Operations Manager decides, up to Rs 1 crore the Head of Supply Chain, above that the CFO."})
    return {"steps": steps, "numbers": nums}


def summary_from_row(r: dict) -> dict:
    p = r["payload"] if isinstance(r["payload"], dict) else {}
    parts = p.get("affected_parts") or []
    delays = [a.get("projected_delay_days") for a in parts if isinstance(a.get("projected_delay_days"), int)]
    family = p.get("event_family") if p.get("event_family") in FAMILIES else None
    impact = p.get("impact_kind") if p.get("impact_kind") in IMPACT_KINDS else None
    hint = p.get("event_status") if p.get("event_status") in SOFT_STATUS_HINTS else None
    status = event_status(r["delivery_status"], r.get("approval_status"), r.get("released_at"), r["action_type"], impact, hint)
    open_ = r.get("approval_status") in ("PENDING", "ESCALATED")
    return {"event_id": r["event_id"],
            "title": derive_title({**p, "event_id": r["event_id"]}, float(r["total_value_inr"]), r["action_type"]), "impact_line": impact_line(p),
            "family": family, "impact_kind": impact, "scope": clean_scope(p.get("scope")), "news": news_from_payload(p),
            "severity": r["severity"], "status": status,
            "worst_case_delay_days": max(delays) if delays else None,
            "parts_count": len(parts), "rfq_count": len(p.get("rfqs") or []),
            "total_inr": float(r["total_value_inr"]),
            "required_level": r.get("required_level") or r.get("approver"),
            "deadline_at": iso(r["deadline_at"]) if open_ else None,
            "seconds_left": r.get("seconds_left") if open_ else None,
            "created_at": iso(r["created_at"]), "updated_at": iso(r.get("last_change_at") or r["updated_at"]),
            "updated": bool(r.get("escalations") or r.get("decided_at") or r.get("reminded_at"))}


def banner_for(summaries: list[dict]) -> dict | None:
    """The single most urgent open approval: HELD first, then least time left."""
    open_ = [s for s in summaries if s["status"] in AWAITING]
    if not open_:
        return None
    s = min(open_, key=lambda x: (x["status"] != "HELD", x["seconds_left"] if x["seconds_left"] is not None else 10**9))
    if s["status"] == "HELD":
        text, level = f"{s['event_id']} is HELD: no approver decided in time. A person must decide; nothing was released.", "error"
    else:
        left = s["seconds_left"] or 0
        h, m = divmod(left // 60, 60)
        text = (f"{s['event_id']} awaits {s['required_level']} (INR {s['total_inr']:,.0f}), {h}h {m:02d}m left."
                + (" Escalated." if s["status"] == "ESCALATED" else ""))
        level = "warn" if (s["status"] == "ESCALATED" or left < 3600) else "info"
    return {"event_id": s["event_id"], "text": text, "level": level, "total_inr": s["total_inr"],
            "seconds_left": s["seconds_left"], "status": s["status"]}


def brief_text(r: dict) -> str:
    p = r["payload"] if isinstance(r["payload"], dict) else {}
    lines = [f"{p.get('disruption_summary', '').strip()}", "",
             f"Location: {p.get('disruption_location', 'n/a')}. Severity {r['severity']}. Action: {r['action_type']}. "
             f"Approver required: {r.get('required_level') or r.get('approver')}.", ""]
    def num(v, spec: str) -> str:
        """Format a number, or say it is missing; older or partial records can lack any of these fields."""
        try:
            return format(float(v) if "f" in spec else int(v), spec)
        except (TypeError, ValueError):
            return "n/a"
    for q in p.get("rfqs") or []:
        lines.append(f"- RFQ {q.get('supplier_id') or 'n/a'} / {q.get('part_id') or 'n/a'}: {num(q.get('quantity'), ',')} units at "
                     f"INR {num(q.get('unit_price_inr'), ',.2f')} = INR {num(q.get('est_value_inr'), ',.0f')}, "
                     f"needed within {q.get('required_within_days') or 'n/a'} days.")
    if p.get("rfqs"):
        lines.append(f"\nTotal RFQ value: INR {num(r.get('total_value_inr'), ',.0f')}.")
    return "\n".join(lines).strip()


TIMELINE_TEXT = {
    "RECORDED": "Action recorded in the audit log.",
    "DELIVERED": "Delivered to the approval workflow.",
    "QUEUED": "Delivery failed and was queued for retry.",
    "OPENED": "Approval opened.", "REMINDER": "Reminder sent.", "ESCALATED": "Escalated one level.",
    "HELD": "Held: nobody decided; nothing was released.", "APPROVED": "Approved.", "REJECTED": "Rejected.",
    "RELEASED": "RFQ documents released.", "NOTICE": "Notification queued.", "RUN": "Created by a crew run.",
}


def timeline_item(kind: str, ts, actor: str | None, note: str | None, event_id: str | None = None) -> dict:
    text = TIMELINE_TEXT.get(kind, kind.title())
    if note:
        text = f"{text} {note}"
    item = {"ts": iso(ts), "kind": kind, "actor": actor or "system", "text": text.strip()}
    if event_id is not None:
        item["event_id"] = event_id
    return item


# ------------------------------------------------------------------ run log helpers
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def clean_line(line: str, limit: int = 2000) -> str:
    return _ANSI.sub("", line).rstrip("\r\n").strip()[:limit]


def coverage_rows(events: list[dict]) -> list[dict]:
    """Per family: searches run, sources read, and a result. Search events carry data.sources (hits read) and may carry
    data.events (int) and data.result (EVENTS|UNCONFIRMED|NOTHING|UNAVAILABLE). A `SEARCH UNAVAILABLE` recovery event with
    no hits anywhere in the family gives UNAVAILABLE; otherwise EVENTS if any event was reported, else NOTHING."""
    rows: dict[str, dict] = {}
    for e in events:
        if e.get("kind") not in ("search", "recovery") or not e.get("family"):
            continue
        d = e.get("data") or {}
        r = rows.setdefault(e["family"], {"family": e["family"], "searches": 0, "sources_read": 0, "events": 0, "_res": None, "_unavail": False})
        if e["kind"] == "search":
            r["searches"] += 1
            r["sources_read"] += int(d.get("sources_read", d.get("sources", d.get("results", 0))) or 0)
        elif "UNAVAILABLE" in (e.get("text") or "").upper():
            r["_unavail"] = True
        r["events"] += int(d.get("events", 0) or 0)
        if d.get("result") in ("EVENTS", "UNCONFIRMED", "NOTHING", "UNAVAILABLE"):
            r["_res"] = d["result"]
    out = []
    for r in rows.values():
        res = r.pop("_res")
        unavail = r.pop("_unavail")
        if not res:
            res = "EVENTS" if r["events"] else "UNAVAILABLE" if unavail and not r["sources_read"] else "NOTHING"
        out.append({**r, "result": res})
    return sorted(out, key=lambda x: FAMILIES.index(x["family"]))
