import type {
  Approval, ApproverLevel, AuditItem, CoverageRow, EventDetail, EventSummary, Me, PartRow, PolicyClause, RfqLine,
  SupplierRow, TimelineItem,
} from '../api/types';

const T0 = Date.now();
export const at = (minutes: number) => new Date(T0 + minutes * 60000).toISOString();

export const CFO: ApproverLevel = 'Chief Financial Officer';
export const HEAD: ApproverLevel = 'Head of Supply Chain Management';
export const OPS: ApproverLevel = 'Operations Manager - Procurement';

export const USERS: (Me & { password: string })[] = [
  { id: 'u1', name: 'Meera Nair', email: 'analyst@aravalli.local', role: 'analyst', approver_level: null, password: 'demo' },
  { id: 'u2', name: 'Rohit Sethi', email: 'ops_manager@aravalli.local', role: 'ops_manager', approver_level: OPS, password: 'demo' },
  { id: 'u3', name: 'Anil Verma', email: 'head_scm@aravalli.local', role: 'head_scm', approver_level: HEAD, password: 'demo' },
  { id: 'u4', name: 'Kavita Rao', email: 'cfo@aravalli.local', role: 'cfo', approver_level: CFO, password: 'demo' },
  { id: 'u5', name: 'Imran Qureshi', email: 'buyer@aravalli.local', role: 'buyer', approver_level: null, password: 'demo' },
  { id: 'u6', name: 'Sunita Das', email: 'planner@aravalli.local', role: 'planner', approver_level: null, password: 'demo' },
  { id: 'u7', name: 'Dev Admin', email: 'admin@aravalli.local', role: 'admin', approver_level: null, password: 'demo' },
  { id: 'u8', name: 'Farah Khan', email: 'auditor@aravalli.local', role: 'auditor', approver_level: null, password: 'demo' },
];

const SOP_REORDER = 'SOP-SC-014 s4.2 reorder trigger';

function part(p: Partial<PartRow> & Pick<PartRow, 'part_id' | 'part_name' | 'days_of_cover' | 'daily_consumption'>): PartRow {
  return {
    is_critical: true, delay_days: 21, buffer_days: 5, gap_days: null, shortfall_units: null, rfq_qty: null,
    supplier_id: null, matched_by: 'lane', eligible_backups: 1, action: 'NONE', formula: '', clauses: [SOP_REORDER], erp_matched: true,
    ...p,
  };
}

export const PARTS_A: PartRow[] = [
  part({ part_id: 'P-3002', part_name: 'Cell 21700 (high drain)', days_of_cover: 8, daily_consumption: 1400, gap_days: -18, shortfall_units: 25200, rfq_qty: 26000, supplier_id: 'S301', action: 'RFQ',
    formula: 'Cover 8 d < delay 21 d + buffer 5 d = 26 d, so RFQ. Gap -18 d x 1,400 units/d = 25,200 short; RFQ 26,000 (MOQ rounded).', clauses: [SOP_REORDER, 'SOP-SC-015 s3.1 supplier capacity cap'] }),
  part({ part_id: 'P-1001', part_name: 'Motor controller IC', days_of_cover: 12, daily_consumption: 1100, gap_days: -14, shortfall_units: 15400, rfq_qty: 22000, supplier_id: 'S201', action: 'RFQ',
    formula: 'Cover 12 d < 21 d + 5 d = 26 d, so RFQ. Gap -14 d x 1,100 units/d = 15,400 short; RFQ 22,000 covers delay plus buffer.' }),
  part({ part_id: 'P-2001', part_name: 'Hub motor stator', days_of_cover: 18, daily_consumption: 700, gap_days: -8, shortfall_units: 5600, rfq_qty: 12000, supplier_id: 'S202', action: 'RFQ',
    formula: 'Cover 18 d < 26 d, so RFQ. Gap -8 d x 700 units/d = 5,600 short; RFQ 12,000 (MOQ and 21 d delay).' }),
  part({ part_id: 'P-1002', part_name: 'Battery management IC', days_of_cover: 21, daily_consumption: 600, gap_days: -5, shortfall_units: 3000, rfq_qty: 15000, supplier_id: 'S201', action: 'RFQ',
    formula: 'Cover 21 d < 26 d, so RFQ. Gap -5 d x 600 units/d = 3,000 short; RFQ 15,000 (MOQ rounded).' }),
  part({ part_id: 'P-3001', part_name: 'Cell module 48V', days_of_cover: 35, daily_consumption: 300, gap_days: 9, supplier_id: 'S301', action: 'WATCH', is_critical: false, eligible_backups: 2,
    formula: 'Cover 35 d is not below 21 d + 5 d = 26 d, so no RFQ. Stays on WATCH until cover drops under 26 d.', clauses: [SOP_REORDER, 'SOP-SC-014 s4.4 watch list'] }),
];
export const PART_P5001 = part({ part_id: 'P-5001', part_name: 'Chassis frame, welded', days_of_cover: 25, daily_consumption: 220, delay_days: 10, gap_days: 10, matched_by: 'lane',
  eligible_backups: 2, action: 'NONE', supplier_id: 'S501', is_critical: false,
  formula: 'Cover 25 d is not below delay 10 d + buffer 5 d = 15 d, so no action. Re-check in 24 h.' });
const P1001_C = { ...PARTS_A[1], delay_days: 30, matched_by: 'supplier' as const, action: 'NONE' as const, eligible_backups: 1, rfq_qty: null,
  formula: 'Primary supplier S201 impaired. Backup S202 qualified and holds 1 eligible backup, so no RFQ is needed now.' };
const P1002_C = { ...PARTS_A[3], delay_days: 30, matched_by: 'supplier' as const, action: 'REVIEW' as const, eligible_backups: 0, rfq_qty: null,
  formula: 'Primary supplier S201 impaired. 0 eligible backups remain for P-1002, so analyst review is required before any buy.' };
const P3001_D = { ...PARTS_A[4], delay_days: null, matched_by: 'category' as const, action: 'WATCH' as const, formula: 'Unconfirmed report. Category match (Battery). No delay figure until a second source confirms.' };
const P3002_D = { ...PARTS_A[0], delay_days: null, matched_by: 'category' as const, action: 'WATCH' as const, rfq_qty: null, shortfall_units: null, gap_days: null,
  formula: 'Unconfirmed report. Category match (Battery). Cover 8 d is already low, watch closely.' };

export const RFQS_A: RfqLine[] = [
  { supplier_id: 'S201', supplier_name: 'Penang Semicon Sdn Bhd', part_id: 'P-1001', quantity: 22000, unit_price_inr: 452, est_value_inr: 9944000, required_within_days: 10, justification: 'Cover 12 d against a 21 d port closure plus 5 d buffer.', dispatch_status: 'HELD' },
  { supplier_id: 'S201', supplier_name: 'Penang Semicon Sdn Bhd', part_id: 'P-1002', quantity: 15000, unit_price_inr: 655, est_value_inr: 9825000, required_within_days: 14, justification: 'Cover 21 d against 26 d need.', dispatch_status: 'HELD' },
  { supplier_id: 'S202', supplier_name: 'Hsinchu Motor Works', part_id: 'P-2001', quantity: 12000, unit_price_inr: 930, est_value_inr: 11160000, required_within_days: 12, justification: 'Cover 18 d against 26 d need.', dispatch_status: 'HELD' },
  { supplier_id: 'S301', supplier_name: 'Kaohsiung Cell Co', part_id: 'P-3002', quantity: 26000, unit_price_inr: 745, est_value_inr: 19370000, required_within_days: 7, justification: 'Cover 8 d, lowest in the plant. Quantity exceeds S301 monthly capacity of 15,000.', dispatch_status: 'HELD' },
];
export const TOTAL_A = RFQS_A.reduce((s, r) => s + r.est_value_inr, 0); // 50,299,000

function ev(o: Partial<EventSummary> & Pick<EventSummary, 'event_id' | 'title' | 'status' | 'scope' | 'family'>): EventSummary {
  return {
    impact_kind: 'DELAY', severity: 'L2', worst_case_delay_days: null, parts_count: 0, rfq_count: 0, total_inr: 0, required_level: null,
    news: null, deadline_at: null, seconds_left: null, created_at: at(-90), updated_at: at(-30), updated: false, ...o,
  };
}

export const SUMMARY_A = ev({ event_id: 'DD-0412', title: 'Typhoon closes Kaohsiung and Keelung ports', news: { summary: 'Typhoon closes Kaohsiung and Keelung ports for three days; carriers are omitting calls and expect a backlog of up to three weeks.', location: 'Kaohsiung and Keelung, Taiwan', sources: [{ url: 'https://www.reuters.com/world/asia-pacific/typhoon-taiwan-ports', domain: 'reuters.com' }, { url: 'https://www.freightwaves.com/news/taiwan-ports-closed', domain: 'freightwaves.com' }] }, family: 'WEATHER_DISASTER', scope: { kind: 'lane', label: 'Taiwan ports' },
  status: 'WAITING_APPROVAL', worst_case_delay_days: 21, parts_count: 5, rfq_count: 4, total_inr: TOTAL_A, required_level: CFO, deadline_at: at(300), seconds_left: 300 * 60, updated: true });
export const SUMMARY_B = ev({ event_id: 'DD-0413', title: 'Port workers strike at Yantian, 10 days', news: { summary: 'Dock workers at Yantian began a 10 day strike; terminal operators say priority cargo may still move.', location: 'Yantian, China', sources: [{ url: 'https://www.joc.com/yantian-strike', domain: 'joc.com' }] }, family: 'LABOUR', scope: { kind: 'lane', label: 'Yantian, China' },
  status: 'NO_ACTION', worst_case_delay_days: 10, parts_count: 1, created_at: at(-200), updated_at: at(-180) });
export const SUMMARY_C = ev({ event_id: 'DD-0414', title: 'Fire at Penang Semicon (S201)', news: { summary: 'A fire at the Penang Semicon plant halted one line. The company has not given a restart date.', location: 'Penang, Malaysia', sources: [{ url: 'https://www.theedgemalaysia.com/penang-semicon-fire', domain: 'theedgemalaysia.com' }] }, family: 'SUPPLIER_SPECIFIC', scope: { kind: 'supplier', label: 'S201 Penang Semicon' },
  impact_kind: 'BACKUP_WEAKENED', status: 'BACKUP_WEAKENED', worst_case_delay_days: 30, parts_count: 2, created_at: at(-400), updated_at: at(-380) });
export const SUMMARY_D = ev({ event_id: 'DD-0415', title: 'Li-ion export curbs reported', news: { summary: 'Reports say a major producer may limit lithium-ion cell exports. No official notice has been published yet.', location: 'China', sources: [{ url: 'https://www.scmp.com/economy/li-ion-export-curbs', domain: 'scmp.com' }] }, family: 'TRADE_GEOPOLITICS', scope: { kind: 'category', label: 'Battery' },
  impact_kind: 'SUPPLY_CUT', severity: 'L1', status: 'UNCONFIRMED', parts_count: 2, created_at: at(-600), updated_at: at(-590) });

const tl = (m: number, kind: TimelineItem['kind'], actor: string, text: string): TimelineItem => ({ ts: at(m), kind, actor, text });

function approvalA(): Approval {
  return { event_id: 'DD-0412', status: 'PENDING', required_level: CFO, current_level: CFO, opened_at: at(-180), deadline_at: at(300), seconds_left: 300 * 60,
    window_hours: 8, next_step: 'then it is held. Nothing is released automatically.', can_decide: false, cannot_decide_reason: null,
    decided_by_name: null, decided_by_level: null, decided_at: null, decision_note: null, released_at: null, documents_held: true };
}

export const DETAILS: Record<string, EventDetail> = {
  'DD-0412': {
    summary: SUMMARY_A,
    brief: 'A typhoon has closed Kaohsiung and Keelung for an expected 21 days. Four parts fall below the trigger (cover under delay plus 5 days). Four RFQs totalling \u20B95,02,99,000 are drafted and held until the CFO approves.',
    payload: { event_family: 'WEATHER_DISASTER', impact_kind: 'DELAY', scope: { kind: 'lane', label: 'Taiwan ports', lanes: ['Kaohsiung', 'Keelung'] }, worst_case_delay_days: 21, total_inr: TOTAL_A },
    parts: PARTS_A, rfqs: RFQS_A,
    contingency: [
      'P-3002: 26,000 units exceeds S301 monthly capacity of 15,000. Split the order across S301 and one backup, or accept a partial first lot.',
      'P-3001 stays on WATCH at 35 days of cover. Re-run the trigger after 7 days if the closure continues.',
      'If the CFO window closes with no decision the record is HELD. Nothing is released automatically.',
    ],
    evidence: { sources: ['Reuters: Typhoon shuts Taiwan ports for up to three weeks', 'Taiwan Maritime Bureau advisory 2026-12-04', 'Maersk customer advisory, Kaohsiung terminal'],
      citations: [{ document: 'SOP-SC-014 v3.2', page: 9, clause: 's5 Approval authority' }, { document: 'SOP-SC-014 v3.2', page: 6, clause: 's4.2 Reorder trigger' }, { document: 'SOP-SC-015 v1.0', page: 4, clause: 's3.1 Supplier capacity' }] },
    approval: approvalA(),
    timeline: [tl(-190, 'RECORDED', 'Scout agent', 'Disruption recorded: typhoon, Taiwan ports.'), tl(-185, 'DELIVERED', 'n8n', 'Approval request delivered to the CFO.'), tl(-180, 'OPENED', 'System', 'Approval window opened, 8 h.'), tl(-60, 'REMINDER', 'System', 'Reminder at 50% of the window.')],
  },
  'DD-0413': {
    summary: SUMMARY_B,
    brief: 'Port workers at Yantian are on strike for 10 days. P-5001 has 25 days of cover against a 10 d delay plus 5 d buffer, so no action is needed. Re-check in 24 h.',
    payload: { event_family: 'LABOUR', worst_case_delay_days: 10 }, parts: [PART_P5001], rfqs: [],
    contingency: ['Re-check in 24 h. If the strike extends beyond 20 days, P-5001 falls below trigger.'],
    evidence: { sources: ['Lloyd\'s List: Yantian strike enters day two'], citations: [{ document: 'SOP-SC-014 v3.2', page: 6, clause: 's4.2 Reorder trigger' }] },
    approval: null, timeline: [tl(-200, 'RECORDED', 'Scout agent', 'Disruption recorded: labour, Yantian.'), tl(-195, 'NOTICE', 'Analyst agent', 'Material event, no action needed. Re-check in 24 h.')],
  },
  'DD-0414': {
    summary: SUMMARY_C,
    brief: 'A fire at Penang Semicon (S201) weakens our backup position. P-1002 is left with 0 eligible backups. No RFQ is needed now; an analyst should qualify another supplier.',
    payload: { event_family: 'SUPPLIER_SPECIFIC', impact_kind: 'BACKUP_WEAKENED' }, parts: [P1001_C, P1002_C], rfqs: [],
    contingency: ['Start qualification of a second source for P-1002 (Battery management IC).', 'Ask S201 for a recovery date within 48 h.'],
    evidence: { sources: ['The Star (Malaysia): Fire at Penang industrial zone', 'S201 customer notice'], citations: [{ document: 'SOP-SC-015 v1.0', page: 3, clause: 's2.4 Backup eligibility' }] },
    approval: null, timeline: [tl(-400, 'RECORDED', 'Scout agent', 'Disruption recorded: supplier incident at S201.'), tl(-390, 'NOTICE', 'Analyst agent', 'Backup weakened. P-1002 has 0 eligible backups.')],
  },
  'DD-0415': {
    summary: SUMMARY_D,
    brief: 'One source reports Li-ion export curbs. It is not confirmed, so nothing is decided. The category Battery is watched and the scan re-checks in 24 h.',
    payload: { event_family: 'TRADE_GEOPOLITICS', sources: 1 }, parts: [P3002_D, P3001_D], rfqs: [],
    contingency: ['Wait for a second source. If confirmed, severity rises and the trigger is run on Battery parts.'],
    evidence: { sources: ['Trade blog: Possible Li-ion export curbs (single source)'], citations: [] },
    approval: null, timeline: [tl(-600, 'RECORDED', 'Scout agent', 'Reported by one source. Marked unconfirmed.')],
  },
};

export const ORDER = ['DD-0412', 'DD-0413', 'DD-0414', 'DD-0415'];

export const SUPPLIERS: SupplierRow[] = [
  { supplier_id: 'S201', supplier_name: 'Penang Semicon Sdn Bhd', country: 'Malaysia', avl_status: 'Approved', role_summary: 'Primary for ICs (P-1001, P-1002)', parts: ['P-1001', 'P-1002'] },
  { supplier_id: 'S202', supplier_name: 'Hsinchu Motor Works', country: 'Taiwan', avl_status: 'Approved', role_summary: 'Primary for stators; backup for P-1001', parts: ['P-2001', 'P-1001'] },
  { supplier_id: 'S301', supplier_name: 'Kaohsiung Cell Co', country: 'Taiwan', avl_status: 'Approved', role_summary: 'Primary for cells, monthly capacity 15,000', parts: ['P-3001', 'P-3002'] },
  { supplier_id: 'S302', supplier_name: 'Chennai Cell Systems', country: 'India', avl_status: 'Conditional', role_summary: 'Backup for cells, qualification pending', parts: ['P-3001'] },
  { supplier_id: 'S401', supplier_name: 'Chennai Brakes Ltd', country: 'India', avl_status: 'Approved', role_summary: 'Primary for brakes', parts: ['P-4001'] },
  { supplier_id: 'S501', supplier_name: 'Pune Frames Pvt Ltd', country: 'India', avl_status: 'Approved', role_summary: 'Primary for chassis frames', parts: ['P-5001'] },
];

export const PARTS_ALL: PartRow[] = [
  ...PARTS_A,
  part({ part_id: 'P-4001', part_name: 'Brake assembly', days_of_cover: 40, daily_consumption: 500, supplier_id: 'S401', delay_days: null, gap_days: null, action: 'NONE', is_critical: false, matched_by: 'category', formula: 'No active disruption touches this part.' }),
  { ...PART_P5001 },
].sort((a, b) => a.days_of_cover - b.days_of_cover);

export const CLAUSES: PolicyClause[] = [
  { doc: 'SOP-SC-014 v3.2', page: 6, clause: 's4.2', section: 'Reorder trigger', kind: 'SOP', text: 'An RFQ is raised for a part when days of cover are lower than the expected delay plus the 5-day buffer.' },
  { doc: 'SOP-SC-014 v3.2', page: 7, clause: 's4.4', section: 'Watch list', kind: 'SOP', text: 'A part whose cover is above the trigger but within 10 days of it is kept on the watch list and re-checked.' },
  { doc: 'SOP-SC-014 v3.2', page: 9, clause: 's5', section: 'Approval authority', kind: 'SOP', text: 'Totals up to the Operations Manager limit are approved by the Operations Manager. Higher totals go to the Head of SCM, and above that to the CFO. L2 windows are 8 hours, L3 windows 4 hours, with a reminder at 50% and escalation at expiry. After the CFO window the record is held. No release is automatic.' },
  { doc: 'SOP-SC-015 v1.0', page: 3, clause: 's2.4', section: 'Backup eligibility', kind: 'SOP', text: 'A backup supplier is eligible only if approved on the AVL and not itself affected by the same event.' },
  { doc: 'SOP-SC-015 v1.0', page: 4, clause: 's3.1', section: 'Supplier capacity', kind: 'Contract', text: 'RFQ quantity must not exceed the supplier monthly capacity without a split-sourcing note.' },
];

export const AUDIT: AuditItem[] = ORDER.flatMap((id) => DETAILS[id].timeline.map((t) => ({ ...t, event_id: id }))).sort((a, b) => b.ts.localeCompare(a.ts));

export const COVERAGE_BASE: CoverageRow[] = [
  { family: 'PORT_SHIPPING', searches: 4, sources_read: 18, result: 'NOTHING', events: 0 },
  { family: 'WEATHER_DISASTER', searches: 4, sources_read: 22, result: 'EVENTS', events: 1 },
  { family: 'TRADE_GEOPOLITICS', searches: 3, sources_read: 12, result: 'UNCONFIRMED', events: 1 },
  { family: 'LABOUR', searches: 3, sources_read: 14, result: 'EVENTS', events: 1 },
  { family: 'SUPPLIER_SPECIFIC', searches: 5, sources_read: 20, result: 'EVENTS', events: 1 },
  { family: 'MATERIALS_PRICE', searches: 3, sources_read: 10, result: 'NOTHING', events: 0 },
  { family: 'INFRASTRUCTURE', searches: 2, sources_read: 6, result: 'NOTHING', events: 0 },
  { family: 'HEALTH_SAFETY', searches: 2, sources_read: 0, result: 'UNAVAILABLE', events: 0 },
];
