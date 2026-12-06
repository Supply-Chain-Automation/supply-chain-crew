# Disruption Desk: API contract (v1)

Single source of truth between three parallel streams: **backend** (`api/`, migration V006), **crew** (agents, schemas, exposure) and **frontend** (`web/`). Change it only by agreement; each stream codes to this file.

Conventions: JSON, UTF-8, `snake_case`. Money is rupees as a JSON number (`total_inr`). Times are ISO-8601 UTC strings (`...Z`); the UI shows IST. `seconds_left` is computed by the server. Errors: `{"error": {"code": "SNAKE_CASE", "message": "human text"}}` with a matching HTTP status. Base path `/api`. Auth: session cookie `scm_session` (HttpOnly, SameSite=Lax) set by login; every endpoint except `POST /api/auth/login` and `GET /api/health/live` needs it (401 otherwise).

## Enums
- `role`: `analyst | ops_manager | head_scm | cfo | buyer | planner | admin | auditor`
- `approver_level` (null for non-approvers): `Operations Manager - Procurement | Head of Supply Chain Management | Chief Financial Officer`
- `family`: `PORT_SHIPPING | WEATHER_DISASTER | TRADE_GEOPOLITICS | LABOUR | SUPPLIER_SPECIFIC | MATERIALS_PRICE | INFRASTRUCTURE | HEALTH_SAFETY` (null = unclassified, shown as "Unclassified")
- `impact_kind`: `DELAY | SUPPLY_CUT | BACKUP_WEAKENED | COST | QUALITY` (null = DELAY for old records)
- `severity`: `L1 | L2 | L3 | null`
- `event_status` (what the user reads is a frontend label map): `RECORDING | QUEUED | DEAD | REJECTED_BY_WORKFLOW | WAITING_APPROVAL | ESCALATED | HELD | APPROVED_RELEASED | APPROVED_RELEASE_PENDING | REJECTED | NO_ACTION | BACKUP_WEAKENED | UNCONFIRMED | ANALYST_REVIEW`
- `scope.kind`: `lane | supplier | category`

## Shared shapes
```
Me            { id, name, email, role, approver_level }
Scope         { kind, label }                       // e.g. {kind:"lane", label:"Taiwan ports"}
EventSummary  { event_id, title, family, impact_kind, scope: Scope, severity, status,
                worst_case_delay_days: int|null, parts_count, rfq_count, total_inr,
                required_level: approver_level|null, deadline_at: iso|null, seconds_left: int|null,
                created_at, updated_at, updated: bool }
PartRow       { part_id, part_name, is_critical, days_of_cover, daily_consumption, delay_days: int|null,
                buffer_days, gap_days: number|null, shortfall_units: int|null, rfq_qty: int|null,
                supplier_id: string|null, matched_by: "lane"|"supplier"|"category", eligible_backups: int,
                action: "RFQ"|"WATCH"|"NONE"|"REVIEW", formula: string, clauses: string[], erp_matched: bool }
RfqLine       { supplier_id, supplier_name, part_id, quantity, unit_price_inr, est_value_inr, required_within_days, justification, dispatch_status: "HELD"|"RELEASED"|"SENT"|"ACKNOWLEDGED" }
Citation      { document, page, clause }
Approval      { event_id, status: "PENDING"|"ESCALATED"|"APPROVED"|"REJECTED"|"HELD", required_level, current_level,
                opened_at, deadline_at, seconds_left, window_hours, next_step: string,   // e.g. "then escalates to Head of Supply Chain Management"
                can_decide: bool, cannot_decide_reason: string|null,
                decided_by_name, decided_by_level, decided_at, decision_note, released_at, documents_held: bool }
TimelineItem  { ts, kind: "RECORDED"|"DELIVERED"|"QUEUED"|"OPENED"|"REMINDER"|"ESCALATED"|"HELD"|"APPROVED"|"REJECTED"|"RELEASED"|"NOTICE"|"RUN", actor, text }
RunSummary    { id, status: "QUEUED"|"RUNNING"|"SUCCEEDED"|"FAILED"|"STOPPED", mode: "live"|"replay", focus, demo: bool,
                started_at, finished_at, event_id: string|null, summary: string|null, error: string|null }
RunEvent      { seq, ts, kind: "preflight"|"search"|"recovery"|"sql"|"clause"|"agent"|"n8n"|"warn"|"done"|"log",
                level: "ok"|"info"|"warn"|"error", agent: string|null, family: family|null, text, data: object|null }
CoverageRow   { family, searches, sources_read, result: "EVENTS"|"UNCONFIRMED"|"NOTHING"|"UNAVAILABLE", events }
```

## Endpoints
| Method and path | Request | Response |
|---|---|---|
| `POST /api/auth/login` | `{email, password}` | `Me` (sets cookie) |
| `POST /api/auth/logout` | | `{ok:true}` |
| `GET /api/me` | | `Me` |
| `GET /api/health/live` | | `{ok:true}` (no auth) |
| `GET /api/overview` | | `{counts:{active_disruptions, awaiting_decision, parts_below_trigger, earliest_stockout_days:int\|null, earliest_stockout_part:string\|null}, banner: {event_id, text, level, total_inr, seconds_left, status}\|null, events: EventSummary[], parts_at_risk: PartRow[], last_run: RunSummary\|null, next_scan_at: iso\|null, health:{database:"ok"\|"down", workflows:"ok"\|"down", search:"ok"\|"fallback"\|"down"}}` |
| `GET /api/events?family=&status=&q=` | | `{items: EventSummary[], family_counts: {[family]: int}}` |
| `GET /api/events/{event_id}` | | `{summary: EventSummary, brief: string, payload: object, parts: PartRow[], rfqs: RfqLine[], contingency: string[], evidence:{sources:string[], citations: Citation[]}, approval: Approval\|null, timeline: TimelineItem[]}` |
| `POST /api/runs` | `{focus?: string, mode: "live"\|"replay", simulate_search_failure?: bool}` | `RunSummary` (409 `RUN_IN_PROGRESS` with the running run if one exists) |
| `GET /api/runs` , `GET /api/runs/{id}` | | `RunSummary[]` , `RunSummary` |
| `GET /api/runs/{id}/events?after=seq` | | `RunEvent[]` |
| `GET /api/runs/{id}/stream` | | SSE; each message `event: step`, `data: RunEvent` JSON; final `event: end` with `RunSummary` |
| `GET /api/runs/{id}/coverage` | | `CoverageRow[]` |
| `GET /api/approvals?mine=1` | | `{items: (EventSummary & {approval: Approval})[]}` (mine = records this user may decide, plus others open if `mine=0`) |
| `POST /api/approvals/{event_id}/decision` | `{decision:"APPROVE"\|"REJECT", note?: string (required, >=10 chars, for REJECT), idempotency_key: string}` | `{outcome:"APPROVED"\|"REJECTED"\|"ALREADY_DECIDED"\|"DENIED", approval: Approval}` (DENIED is HTTP 403, ALREADY_DECIDED 409 with the current approval) |
| `POST /api/approvals/{event_id}/remind` | | `{ok:true}` |
| `GET /api/inventory` | | `{parts: PartRow[], lanes: {port, country, open_po_value_inr, parts:int}[], open_pos: object[]}` |
| `GET /api/suppliers` | | `{items: {supplier_id, supplier_name, country, avl_status, role_summary, parts: string[]}[]}` |
| `GET /api/policy/clauses?q=` | | `{items: {doc, page, clause, section, kind, text}[]}` |
| `GET /api/audit?event_id=&q=` | | `{items: (TimelineItem & {event_id})[]}`; `GET /api/audit/export.csv` same filters |
| `GET /api/admin/health` | | `{checks:{name, status:"ok"\|"warn"\|"down", detail, checked_at}[]}` |
| `GET/PUT/DELETE /api/admin/routes` | PUT `{recipient, email}`; DELETE `?recipient=` | `{items:{recipient, email\|null, configured:bool}[]}` |
| `GET /api/admin/dlq` , `POST /api/admin/dlq/{id}/retry` | | `{items:{id, event_id, status, attempts, next_retry_at, last_error}[]}` , `{ok:true}` |
| `GET /api/signals`, `POST /api/signals` | | Phase 2: answer `501 NOT_IMPLEMENTED` |

Role rules enforced server-side: start/stop runs `analyst|admin`; decide `ops_manager|head_scm|cfo` and only if the person's `approver_level` is at or above `required_level` (the database function `approval_decide()` is the final authority); remind `analyst|admin|ops_manager|head_scm|cfo`; admin routes `admin`; audit read `analyst|head_scm|cfo|admin|auditor`; every other GET any signed-in user.

## Database objects added by V006 (backend stream owns the migration)
`users(id, email unique, name, role, approver_level, password_hash, active)`, `runs(id, status, mode, focus, demo, started_at, finished_at, event_id, summary, error, started_by)`, `run_events(run_id, seq, ts, kind, level, agent, family, text, data jsonb)`, and `decided_by_user` (user id) on the approval decision record. Demo users seeded for local use only (one per role, email `<role>@aravalli.local`, e.g. `cfo@aravalli.local`, password `demo`, clearly marked as development accounts). `GET /api/events` `family_counts` has an `UNCLASSIFIED` key for events whose family is null (also accepted as the `family` filter). `POST /api/runs` 409 returns `{"error":{"code":"RUN_IN_PROGRESS","message":...,"run":RunSummary}}`. Extra endpoint: `POST /api/runs/{id}/stop` (analyst|admin).

## Run log hook (`tools/run_log.py`)
`emit(kind, text, *, level="info", agent=None, family=None, data=None)` is a no-op unless env `SCM_RUN_ID` is set; it never raises. The crew stream calls it from tools (search results with `family`, recoveries, SQL, clause look-ups); the backend stream calls it from `main.py` callbacks and fills in the implementation.

## Crew output additions (crew stream owns)
`ActionPayload` gains optional `event_family`, `impact_kind`, `scope` (`{kind, label, supplier_ids[], part_categories[], lanes[]}`). Absent on older records. No policy numbers change (SOP-SC-014 v3.2 and SOP-SC-015 v1.0 stay as they are; policy decisions E5 are pending the Head of SCM).


## Addition: `EventSummary.news`
`news: { summary: string, location: string|null, sources: {url: string, domain: string}[] } | null`. Taken from the payload `disruption_summary`, `disruption_location` and `sources` (http/https only). Null when a record has neither text nor links.
