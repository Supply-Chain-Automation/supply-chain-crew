// Hand-written from docs/API_CONTRACT.md (v1). Keep in sync by agreement only.
export type Role = 'analyst' | 'ops_manager' | 'head_scm' | 'cfo' | 'buyer' | 'planner' | 'admin' | 'auditor';
export type ApproverLevel =
  | 'Operations Manager - Procurement'
  | 'Head of Supply Chain Management'
  | 'Chief Financial Officer';
export type Family =
  | 'PORT_SHIPPING' | 'WEATHER_DISASTER' | 'TRADE_GEOPOLITICS' | 'LABOUR'
  | 'SUPPLIER_SPECIFIC' | 'MATERIALS_PRICE' | 'INFRASTRUCTURE' | 'HEALTH_SAFETY';
export type ImpactKind = 'DELAY' | 'SUPPLY_CUT' | 'BACKUP_WEAKENED' | 'COST' | 'QUALITY';
export type Severity = 'L1' | 'L2' | 'L3';
export type EventStatus =
  | 'RECORDING' | 'QUEUED' | 'DEAD' | 'REJECTED_BY_WORKFLOW' | 'WAITING_APPROVAL' | 'ESCALATED'
  | 'HELD' | 'APPROVED_RELEASED' | 'APPROVED_RELEASE_PENDING' | 'REJECTED' | 'NO_ACTION'
  | 'BACKUP_WEAKENED' | 'UNCONFIRMED' | 'ANALYST_REVIEW';
export type ScopeKind = 'lane' | 'supplier' | 'category';

export interface Me { id: string; name: string; email: string; role: Role; approver_level: ApproverLevel | null }
export interface NewsSource {
  url: string;
  domain: string;
  title?: string | null;
  outlet?: string | null;
  date?: string | null;
  age_days?: number | null;
  excerpt?: string | null;
}
export interface News {
  summary: string;
  location: string | null;
  sources: NewsSource[];
  scraped_at?: string | null;
  method?: string | null;
  outlets?: number | null;
  confirmed?: boolean | null;
}
export interface StoryStep { k: string; t: string }
export interface StoryNumber { label: string; plain: string }
export interface Story { steps: StoryStep[]; numbers: StoryNumber[] }
export interface NewsRefreshResult {
  scraped_at: string;
  method: string;
  queries: string[];
  confirmation: { outlets: number; confirmed: boolean; note: string };
  items: NewsSource[];
}
export interface Scope { kind: ScopeKind; label: string }
export interface EventSummary {
  event_id: string; title: string; impact_line?: string | null; family: Family | null; impact_kind: ImpactKind | null; scope: Scope | null; news: News | null;
  severity: Severity | null; status: EventStatus; worst_case_delay_days: number | null;
  parts_count: number; rfq_count: number; total_inr: number; required_level: ApproverLevel | null;
  deadline_at: string | null; seconds_left: number | null; created_at: string; updated_at: string; updated: boolean;
}
export interface PartRow {
  part_id: string; part_name: string; is_critical: boolean; days_of_cover: number; daily_consumption: number;
  delay_days: number | null; buffer_days: number; gap_days: number | null; shortfall_units: number | null;
  rfq_qty: number | null; supplier_id: string | null; matched_by: 'lane' | 'supplier' | 'category';
  eligible_backups: number; action: 'RFQ' | 'WATCH' | 'NONE' | 'REVIEW'; formula: string; clauses: string[]; erp_matched: boolean;
}
export type DispatchStatus = 'HELD' | 'RELEASED' | 'SENT' | 'ACKNOWLEDGED';
export interface RfqLine {
  supplier_id: string; supplier_name: string; part_id: string; quantity: number; unit_price_inr: number;
  est_value_inr: number; required_within_days: number; justification: string; dispatch_status: DispatchStatus;
}
export interface Citation { document: string; page: number; clause: string }
export type ApprovalStatus = 'PENDING' | 'ESCALATED' | 'APPROVED' | 'REJECTED' | 'HELD';
export interface Approval {
  event_id: string; status: ApprovalStatus; required_level: ApproverLevel; current_level: ApproverLevel;
  opened_at: string; deadline_at: string; seconds_left: number; window_hours: number; next_step: string;
  can_decide: boolean; cannot_decide_reason: string | null;
  decided_by_name: string | null; decided_by_level: ApproverLevel | null; decided_at: string | null;
  decision_note: string | null; released_at: string | null; documents_held: boolean;
}
export type TimelineKind =
  | 'RECORDED' | 'DELIVERED' | 'QUEUED' | 'OPENED' | 'REMINDER' | 'ESCALATED' | 'HELD' | 'APPROVED'
  | 'REJECTED' | 'RELEASED' | 'NOTICE' | 'RUN';
export interface TimelineItem { ts: string; kind: TimelineKind; actor: string; text: string }
export type RunStatus = 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'STOPPED';
export interface RunSummary {
  id: string; status: RunStatus; mode: 'live' | 'replay'; focus: string; demo: boolean; started_at: string;
  finished_at: string | null; event_id: string | null; summary: string | null; error: string | null;
}
export type RunEventKind = 'preflight' | 'search' | 'recovery' | 'sql' | 'clause' | 'agent' | 'n8n' | 'warn' | 'done' | 'log';
export interface RunEvent {
  seq: number; ts: string; kind: RunEventKind; level: 'ok' | 'info' | 'warn' | 'error'; agent: string | null;
  family: Family | null; text: string; data: Record<string, unknown> | null;
}
export type CoverageResult = 'EVENTS' | 'UNCONFIRMED' | 'NOTHING' | 'UNAVAILABLE';
export interface CoverageRow { family: Family; searches: number; sources_read: number; result: CoverageResult; events: number }

export interface Banner { event_id: string; text: string; level: Severity | null; total_inr: number; seconds_left: number | null; status: EventStatus }
export interface Overview {
  counts: { active_disruptions: number; awaiting_decision: number; parts_below_trigger: number; earliest_stockout_days: number | null; earliest_stockout_part: string | null };
  banner: Banner | null; events: EventSummary[]; parts_at_risk: PartRow[]; last_run: RunSummary | null; next_scan_at: string | null;
  health: { database: 'ok' | 'down'; workflows: 'ok' | 'down'; search: 'ok' | 'fallback' | 'down' };
}
export interface EventList { items: EventSummary[]; family_counts: Partial<Record<Family, number>> }
export interface EventDetail {
  story?: Story; summary: EventSummary; brief: string; payload: Record<string, unknown>; parts: PartRow[]; rfqs: RfqLine[];
  contingency: string[]; evidence: { sources: string[]; citations: Citation[] }; approval: Approval | null; timeline: TimelineItem[];
}
export type ApprovalItem = EventSummary & { approval: Approval };
export interface DecisionRequest { decision: 'APPROVE' | 'REJECT'; note?: string; idempotency_key: string }
export interface DecisionResponse { outcome: 'APPROVED' | 'REJECTED' | 'ALREADY_DECIDED' | 'DENIED'; approval: Approval }
export interface Inventory {
  parts: PartRow[]; lanes: { port: string; country: string; open_po_value_inr: number; parts: number }[]; open_pos: Record<string, unknown>[];
}
export interface SupplierRow { supplier_id: string; supplier_name: string; country: string; avl_status: string; role_summary: string; parts: string[] }
export interface PolicyClause { doc: string; page: number; clause: string; section: string; kind: string; text: string }
export interface AuditItem extends TimelineItem { event_id: string }
export interface HealthCheck { name: string; status: 'ok' | 'warn' | 'down'; detail: string; checked_at: string }
export interface RouteRow { recipient: string; email: string | null; configured: boolean }
export interface DlqRow { id: string; event_id: string; status: string; attempts: number; next_retry_at: string | null; last_error: string | null }
export interface ApiErrorBody { error: { code: string; message: string } }
