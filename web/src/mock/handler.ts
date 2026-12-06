import type {
  Approval, ApprovalItem, CoverageRow, DecisionRequest, DlqRow, EventSummary, Family, HealthCheck, Me, Overview, RouteRow,
  RunEvent, RunSummary,
} from '../api/types';
import { canDecideAt, shortLevel } from '../lib/status';
import {
  AUDIT, CLAUSES, COVERAGE_BASE, DETAILS, ORDER, PARTS_A, PARTS_ALL, SUPPLIERS, USERS, at,
} from './data';

export interface MockResponse { status: number; body: unknown }
const ok = (body: unknown): MockResponse => ({ status: 200, body });
const err = (status: number, code: string, message: string, extra?: object): MockResponse => ({ status, body: { error: { code, message }, ...extra } });

let me: Me | null = null;
try { const s = sessionStorage.getItem('mock_me'); if (s) me = JSON.parse(s); } catch { /* ignore */ }

const decisions = new Map<string, MockResponse>();
const routes: RouteRow[] = [
  { recipient: 'ops_manager', email: 'ops.manager@aravalli.local', configured: true },
  { recipient: 'head_scm', email: 'head.scm@aravalli.local', configured: true },
  { recipient: 'cfo', email: null, configured: false },
];
const dlq: DlqRow[] = [{ id: 'dlq-7', event_id: 'DD-0409', status: 'DEAD', attempts: 6, next_retry_at: null, last_error: 'Webhook returned 502 from the mail relay' }];
const runs: RunSummary[] = [{ id: 'run-0', status: 'SUCCEEDED', mode: 'live', focus: '', demo: false, started_at: at(-95), finished_at: at(-88), event_id: 'DD-0412', summary: '4 events recorded, 1 waiting on approval.', error: null }];
const seedEv = (seq: number, kind: RunEvent['kind'], level: RunEvent['level'], text: string, family: Family | null = null): RunEvent => ({ seq, ts: at(-95 + seq), kind, level, agent: null, family, text, data: null });
const runEvents = new Map<string, RunEvent[]>([['run-0', [
  seedEv(1, 'preflight', 'ok', 'Database reachable, 7 parts and 6 suppliers loaded.'), seedEv(2, 'search', 'info', 'Searching typhoon and flood alerts', 'WEATHER_DISASTER'),
  seedEv(3, 'recovery', 'warn', 'Search failed once. Recovered with the fallback provider.', 'WEATHER_DISASTER'), seedEv(4, 'search', 'warn', 'Health and safety search could not run.', 'HEALTH_SAFETY'),
  seedEv(5, 'sql', 'info', 'SELECT part_id, days_of_cover FROM v_part_risk ORDER BY days_of_cover'), seedEv(6, 'clause', 'info', 'SOP-SC-014 s4.2 reorder trigger applied to 5 parts'),
  seedEv(7, 'done', 'ok', 'Run finished. 4 events recorded, 1 waiting on approval.')]]]);
const runCoverage = new Map<string, CoverageRow[]>([['run-0', COVERAGE_BASE]]);
const listeners = new Map<string, Set<(e: RunEvent | 'end') => void>>();

function eventsList(): EventSummary[] { return ORDER.map((id) => DETAILS[id].summary); }
function liveSeconds(s: EventSummary): EventSummary {
  if (!s.deadline_at) return s;
  return { ...s, seconds_left: Math.floor((new Date(s.deadline_at).getTime() - Date.now()) / 1000) };
}
function approvalFor(id: string): Approval | null {
  const a = DETAILS[id]?.approval;
  if (!a) return null;
  const seconds_left = Math.floor((new Date(a.deadline_at).getTime() - Date.now()) / 1000);
  const open = a.status === 'PENDING' || a.status === 'ESCALATED';
  const can = !!me && open && canDecideAt(me.approver_level, a.required_level) && ['ops_manager', 'head_scm', 'cfo'].includes(me.role);
  let reason: string | null = null;
  if (!can && open) {
    reason = me?.approver_level ? `Needs ${shortLevel(a.required_level)}. Your level is ${shortLevel(me.approver_level)}.` : `Only approvers can decide. This needs ${shortLevel(a.required_level)}.`;
  }
  return { ...a, seconds_left, can_decide: can, cannot_decide_reason: reason };
}
function sync(id: string) { const d = DETAILS[id]; d.approval = approvalFor(id); d.summary = liveSeconds(d.summary); return d; }

function qs(path: string) { return new URL(path, 'http://x'); }

// ---- runs engine
function scriptFor(focus: string, mode: 'live' | 'replay', simulate: boolean): { delay: number; ev: Omit<RunEvent, 'seq' | 'ts'> }[] {
  const E = (kind: RunEvent['kind'], level: RunEvent['level'], text: string, agent: string | null = null, family: Family | null = null) =>
    ({ delay: 700, ev: { kind, level, text, agent, family, data: null } });
  const fams: [Family, string][] = [['PORT_SHIPPING', 'port congestion and closures'], ['WEATHER_DISASTER', 'typhoon and flood alerts'], ['TRADE_GEOPOLITICS', 'export curbs and tariffs'],
    ['LABOUR', 'strikes at ports and plants'], ['SUPPLIER_SPECIFIC', 'supplier fires, recalls and insolvency']];
  const out = [
    E('preflight', 'ok', 'Database reachable, 7 parts and 6 suppliers loaded.'),
    E('preflight', 'ok', 'Workflow engine reachable.'),
    E('preflight', simulate ? 'warn' : 'ok', simulate ? 'Primary search provider is not answering. Fallback will be used.' : 'Search provider reachable.'),
  ];
  if (mode === 'replay') out.push(E('log', 'info', 'Replay mode: saved news is used, no live search.'));
  if (focus) out.push(E('log', 'info', `Focus for this run: ${focus}`));
  for (const [f, t] of fams) {
    out.push(E('search', 'info', `Searching ${t}`, 'Scout', f));
    if (simulate && f === 'WEATHER_DISASTER') out.push(E('recovery', 'warn', 'Search failed twice. Recovered with the fallback provider.', 'Scout', f));
    out.push(E('search', 'ok', `Read ${3 + out.length % 4} sources for ${t}`, 'Scout', f));
  }
  out.push(E('agent', 'info', 'Scout handed 4 candidate events to the Analyst.', 'Scout'));
  out.push(E('sql', 'info', 'SELECT part_id, days_of_cover FROM v_part_risk ORDER BY days_of_cover', 'Analyst'));
  out.push(E('clause', 'info', 'SOP-SC-014 s4.2 reorder trigger applied to 5 parts', 'Coordinator'));
  out.push(E('n8n', 'ok', 'Approval request created for DD-0412 (waiting on CFO).', 'Coordinator'));
  out.push(E('done', 'ok', 'Run finished. 4 events recorded, 1 waiting on approval.'));
  return out;
}

function startRun(body: { focus?: string; mode: 'live' | 'replay'; simulate_search_failure?: boolean }): MockResponse {
  const running = runs.find((r) => r.status === 'RUNNING' || r.status === 'QUEUED');
  if (running) return { status: 409, body: running };
  const simulate = !!body.simulate_search_failure;
  const run: RunSummary = { id: `run-${runs.length + 1}`, status: 'RUNNING', mode: body.mode, focus: body.focus ?? '', demo: simulate || body.mode === 'replay',
    started_at: new Date().toISOString(), finished_at: null, event_id: null, summary: null, error: null };
  runs.unshift(run); runEvents.set(run.id, []); listeners.set(run.id, new Set());
  const cov = COVERAGE_BASE.map((c) => ({ ...c }));
  if (simulate) { const w = cov.find((c) => c.family === 'WEATHER_DISASTER'); if (w) w.sources_read = 9; }
  if (body.focus) { const f = cov.find((c) => body.focus!.toLowerCase().includes(c.family.toLowerCase().replace('_', ' ').split(' ')[0])); if (f && f.result === 'UNAVAILABLE') { f.result = 'NOTHING'; f.sources_read = 7; } }
  runCoverage.set(run.id, cov);
  let t = 0; let seq = 0;
  for (const step of scriptFor(run.focus, run.mode, simulate)) {
    t += step.delay;
    setTimeout(() => {
      const e: RunEvent = { ...step.ev, seq: ++seq, ts: new Date().toISOString() };
      runEvents.get(run.id)!.push(e);
      listeners.get(run.id)!.forEach((l) => l(e));
    }, t);
  }
  setTimeout(() => {
    run.status = 'SUCCEEDED'; run.finished_at = new Date().toISOString(); run.event_id = 'DD-0412'; run.summary = '4 events recorded, 1 waiting on approval.';
    listeners.get(run.id)!.forEach((l) => l('end'));
  }, t + 400);
  return ok(run);
}

export function mockStream(id: string, onStep: (e: RunEvent) => void, onEnd: (r: RunSummary) => void): () => void {
  const set = listeners.get(id);
  const run = runs.find((r) => r.id === id);
  if (!set || !run) { return () => undefined; }
  (runEvents.get(id) ?? []).forEach(onStep);
  if (run.status !== 'RUNNING') { onEnd(run); return () => undefined; }
  const l = (e: RunEvent | 'end') => (e === 'end' ? onEnd(run) : onStep(e));
  set.add(l);
  return () => set.delete(l);
}

// ---- router
export async function mockRequest(method: string, path: string, body?: unknown): Promise<MockResponse> {
  await new Promise((r) => setTimeout(r, 120));
  const u = qs(path);
  const p = u.pathname.replace(/^\/api/, '');
  const q = u.searchParams;
  const m = method.toUpperCase();

  if (p === '/health/live') return ok({ ok: true });
  if (p === '/auth/login' && m === 'POST') {
    const b = body as { email: string; password: string };
    const user = USERS.find((x) => x.email.toLowerCase() === b.email.trim().toLowerCase() && x.password === b.password);
    if (!user) return err(401, 'INVALID_CREDENTIALS', 'Email or password is not right.');
    const { password: _pw, ...rest } = user; void _pw;
    me = rest; try { sessionStorage.setItem('mock_me', JSON.stringify(me)); } catch { /* ignore */ }
    return ok(me);
  }
  if (p === '/auth/logout') { me = null; try { sessionStorage.removeItem('mock_me'); } catch { /* ignore */ } return ok({ ok: true }); }
  if (!me) return err(401, 'UNAUTHENTICATED', 'Please sign in.');
  if (p === '/me') return ok(me);

  if (p === '/overview') {
    const events = eventsList().map(liveSeconds);
    const a = sync('DD-0412').approval!;
    const open = a.status === 'PENDING' || a.status === 'ESCALATED';
    const risky = PARTS_A.filter((x) => x.days_of_cover < 26 || x.action === 'WATCH').sort((x, y) => x.days_of_cover - y.days_of_cover);
    const o: Overview = {
      counts: { active_disruptions: events.length, awaiting_decision: open ? 1 : 0, parts_below_trigger: risky.filter((x) => x.action === 'RFQ').length, earliest_stockout_days: 8, earliest_stockout_part: 'P-3002' },
      banner: open ? { event_id: 'DD-0412', text: `Typhoon at Taiwan ports: ${a.current_level === me.approver_level ? 'your decision is needed' : 'waiting on ' + shortLevel(a.required_level)}`, level: 'L2', total_inr: events[0].total_inr, seconds_left: a.seconds_left, status: events[0].status } : null,
      events, parts_at_risk: risky, last_run: runs[0],
      next_scan_at: at(25), health: { database: 'ok', workflows: 'ok', search: 'fallback' },
    };
    return ok(o);
  }
  if (p === '/events') {
    const fam = q.get('family'); const st = q.get('status'); const s = (q.get('q') ?? '').toLowerCase();
    const all = eventsList().map(liveSeconds);
    const counts: Record<string, number> = {};
    all.forEach((e) => { const k = e.family ?? 'UNCLASSIFIED'; counts[k] = (counts[k] ?? 0) + 1; });
    const items = all.filter((e) => (!fam || e.family === fam) && (!st || e.status === st) && (!s || e.title.toLowerCase().includes(s) || (e.scope?.label ?? '').toLowerCase().includes(s)));
    return ok({ items, family_counts: counts });
  }
  let mm = p.match(/^\/events\/([\w-]+)$/);
  if (mm) { const d = DETAILS[mm[1]]; return d ? ok(sync(mm[1])) : err(404, 'NOT_FOUND', 'That disruption does not exist.'); }

  if (p === '/runs' && m === 'POST') {
    if (!['analyst', 'admin'].includes(me.role)) return err(403, 'FORBIDDEN', 'Only analysts and admins can start runs.');
    return startRun(body as never);
  }
  if (p === '/runs') return ok(runs);
  mm = p.match(/^\/runs\/([\w-]+)(\/events|\/coverage)?$/);
  if (mm) {
    const run = runs.find((r) => r.id === mm![1]);
    if (!run) return err(404, 'NOT_FOUND', 'That run does not exist.');
    if (mm[2] === '/events') return ok((runEvents.get(run.id) ?? []).filter((e) => e.seq > Number(q.get('after') ?? 0)));
    if (mm[2] === '/coverage') return ok(runCoverage.get(run.id) ?? []);
    return ok(run);
  }

  if (p === '/approvals') {
    const mine = q.get('mine') !== '0';
    const items: ApprovalItem[] = [];
    for (const id of ORDER) {
      const a = sync(id).approval;
      if (!a || (a.status !== 'PENDING' && a.status !== 'ESCALATED')) continue;
      if (mine && !a.can_decide) continue;
      items.push({ ...DETAILS[id].summary, approval: a });
    }
    return ok({ items });
  }
  mm = p.match(/^\/approvals\/([\w-]+)\/(decision|remind)$/);
  if (mm) {
    const id = mm[1]; const d = DETAILS[id];
    if (!d?.approval) return err(404, 'NOT_FOUND', 'No approval exists for that record.');
    if (mm[2] === 'remind') {
      d.timeline.push({ ts: new Date().toISOString(), kind: 'REMINDER', actor: me.name, text: 'Reminder sent.' }); return ok({ ok: true });
    }
    const b = body as DecisionRequest;
    const prior = decisions.get(b.idempotency_key); if (prior) return prior;
    const cur = approvalFor(id)!;
    let res: MockResponse;
    if (cur.status === 'APPROVED' || cur.status === 'REJECTED' || cur.status === 'HELD') res = { status: 409, body: { outcome: 'ALREADY_DECIDED', approval: cur } };
    else if (!cur.can_decide) res = { status: 403, body: { outcome: 'DENIED', approval: cur } };
    else if (b.decision === 'REJECT' && (b.note ?? '').trim().length < 10) return err(422, 'NOTE_REQUIRED', 'A rejection needs a reason of at least 10 characters.');
    else {
      const approve = b.decision === 'APPROVE';
      const next: Approval = { ...cur, status: approve ? 'APPROVED' : 'REJECTED', decided_by_name: me.name, decided_by_level: me.approver_level, decided_at: new Date().toISOString(),
        decision_note: b.note ?? null, released_at: approve ? new Date().toISOString() : null, documents_held: !approve, can_decide: false, cannot_decide_reason: null };
      d.approval = next;
      d.summary = { ...d.summary, status: approve ? 'APPROVED_RELEASED' : 'REJECTED', seconds_left: null, updated: true };
      d.rfqs = d.rfqs.map((r) => ({ ...r, dispatch_status: approve ? 'RELEASED' : 'HELD' }));
      d.timeline.push({ ts: new Date().toISOString(), kind: approve ? 'APPROVED' : 'REJECTED', actor: me.name, text: approve ? 'Approved. RFQs released.' : `Rejected: ${b.note}` });
      res = ok({ outcome: approve ? 'APPROVED' : 'REJECTED', approval: next });
    }
    decisions.set(b.idempotency_key, res); return res;
  }

  if (p === '/inventory') {
    return ok({ parts: PARTS_ALL, lanes: [
      { port: 'Kaohsiung', country: 'Taiwan', open_po_value_inr: 31400000, parts: 3 }, { port: 'Keelung', country: 'Taiwan', open_po_value_inr: 18900000, parts: 2 },
      { port: 'Yantian', country: 'China', open_po_value_inr: 9600000, parts: 1 }, { port: 'Penang', country: 'Malaysia', open_po_value_inr: 12200000, parts: 2 }], open_pos: [] });
  }
  if (p === '/suppliers') return ok({ items: SUPPLIERS });
  if (p === '/policy/clauses') {
    const s = (q.get('q') ?? '').toLowerCase();
    return ok({ items: CLAUSES.filter((c) => !s || `${c.doc} ${c.clause} ${c.section} ${c.text}`.toLowerCase().includes(s)) });
  }
  if (p === '/audit') {
    if (!['analyst', 'head_scm', 'cfo', 'admin', 'auditor'].includes(me.role)) return err(403, 'FORBIDDEN', 'Your role cannot read the audit trail.');
    const s = (q.get('q') ?? '').toLowerCase(); const e = q.get('event_id');
    return ok({ items: AUDIT.filter((a) => (!e || a.event_id === e) && (!s || `${a.text} ${a.actor}`.toLowerCase().includes(s))) });
  }
  if (p.startsWith('/admin')) {
    if (me.role !== 'admin') return err(403, 'FORBIDDEN', 'Admin only.');
    if (p === '/admin/health') {
      const checks: HealthCheck[] = [
        { name: 'Database', status: 'ok', detail: 'Postgres 16 answering in 4 ms', checked_at: at(0) }, { name: 'Workflow engine (n8n)', status: 'ok', detail: '4 workflows active', checked_at: at(0) },
        { name: 'Search provider', status: 'warn', detail: 'Primary slow, fallback in use', checked_at: at(0) }, { name: 'Email delivery', status: 'warn', detail: '1 delivery in the failed queue', checked_at: at(0) }];
      return ok({ checks });
    }
    if (p === '/admin/routes') {
      if (m === 'PUT') { const b = body as { recipient: string; email: string }; const r = routes.find((x) => x.recipient === b.recipient); if (r) { r.email = b.email; r.configured = true; } }
      if (m === 'DELETE') { const r = routes.find((x) => x.recipient === q.get('recipient')); if (r) { r.email = null; r.configured = false; } }
      return ok({ items: routes });
    }
    if (p === '/admin/dlq') return ok({ items: dlq });
    mm = p.match(/^\/admin\/dlq\/([\w-]+)\/retry$/);
    if (mm) { const i = dlq.findIndex((x) => x.id === mm![1]); if (i >= 0) dlq[i] = { ...dlq[i], status: 'QUEUED', attempts: 0, last_error: null, next_retry_at: at(5) }; return ok({ ok: true }); }
  }
  if (p.startsWith('/signals')) return err(501, 'NOT_IMPLEMENTED', 'Signals arrive in Phase 2.');
  return err(404, 'NOT_FOUND', `Unknown endpoint ${p}`);
}
