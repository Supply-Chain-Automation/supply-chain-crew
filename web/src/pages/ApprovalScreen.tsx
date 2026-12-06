import { useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, get, post } from '../api/client';
import { useAuth } from '../api/auth';
import type { Approval, DecisionResponse, EventDetail } from '../api/types';
import { Chip, Countdown, NewsCard, Q, SeverityChip, Sheet, StatusChip, StoryCard } from '../components/ui';
import { formatInr, formatInrCompact, formatNum, formatDateTime } from '../lib/format';
import { shortLevel, statusLabel } from '../lib/status';

type Mode = null | 'approve' | 'reject';

function Decision({ d, onDone }: { d: EventDetail; onDone: (msg: string) => void }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<Mode>(null);
  const [note, setNote] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const key = useRef<string>('');
  const a = d.approval!; const s = d.summary;
  const n = d.rfqs.length;
  const suppliers = [...new Map(d.rfqs.map((r) => [r.supplier_id, r.supplier_name])).entries()];
  const open = (m: Mode) => { key.current = crypto.randomUUID(); setProblem(null); setNote(''); setMode(m); };

  const mut = useMutation({
    mutationFn: (decision: 'APPROVE' | 'REJECT') => post<DecisionResponse>(`/approvals/${s.event_id}/decision`, { decision, note: decision === 'REJECT' ? note.trim() : undefined, idempotency_key: key.current }),
    onSuccess: (r) => { setMode(null); qc.invalidateQueries(); onDone(r.outcome === 'APPROVED' ? `Approved. ${n} ${n === 1 ? 'RFQ is' : 'RFQs are'} being released.` : 'Rejected. Nothing was sent.'); },
    onError: (e) => {
      const body = (e instanceof ApiError ? e.body : null) as { approval?: Approval } | null;
      if (e instanceof ApiError && e.code === 'ALREADY_DECIDED') {
        setMode(null); qc.invalidateQueries();
        const ap = body?.approval;
        onDone(`Already decided${ap?.decided_by_name ? ` by ${ap.decided_by_name}` : ''}. Your click changed nothing.`);
      } else if (e instanceof ApiError && e.code === 'DENIED') {
        setProblem(`You cannot decide this one. ${body?.approval?.cannot_decide_reason ?? `It needs ${shortLevel(a.required_level)}.`}`);
      } else setProblem(e instanceof ApiError ? e.message : 'Could not send your decision. Check your connection and try again. Retrying is safe, it will not send twice.');
    },
  });
  const noteOk = note.trim().length >= 10;
  return (
    <>
      <div className="actionbar" role="region" aria-label="Decision">
        <div className="in">
          <button className="btn primary" onClick={() => open('approve')}>Approve and release {n} {n === 1 ? 'RFQ' : 'RFQs'}</button>
          <button className="btn danger" onClick={() => open('reject')}>Reject</button>
        </div>
      </div>
      <Sheet open={mode === 'approve'} onClose={() => !mut.isPending && setMode(null)} title="Confirm approval">
        <p className="muted">You are releasing purchase requests to suppliers. This cannot be taken back once sent.</p>
        <dl className="kv"><dt>Total</dt><dd style={{ fontFamily: 'var(--f-display)', fontSize: 28, color: 'var(--accent)' }} className="num">{formatInr(s.total_inr)}</dd><dt>RFQs</dt><dd>{n}</dd><dt>Suppliers</dt><dd>{suppliers.map(([id, nm]) => `${nm} (${id})`).join(', ')}</dd></dl>
        {problem && <p className="errtext" role="alert">{problem}</p>}
        <button className="btn primary" disabled={mut.isPending} onClick={() => mut.mutate('APPROVE')}>{mut.isPending ? 'Sending...' : `Approve and release ${n} ${n === 1 ? 'RFQ' : 'RFQs'}`}</button>
        <button className="btn" disabled={mut.isPending} onClick={() => setMode(null)}>Go back</button>
      </Sheet>
      <Sheet open={mode === 'reject'} onClose={() => !mut.isPending && setMode(null)} title="Reject this request">
        <p className="muted">Nothing will be sent to suppliers. The reason is kept in the audit trail.</p>
        <div className="field"><label htmlFor="why">Reason (at least 10 characters)</label><textarea id="why" value={note} onChange={(e) => setNote(e.target.value)} aria-describedby="why-h" />
          <span className="hint" id="why-h">{note.trim().length} / 10 characters minimum</span></div>
        {problem && <p className="errtext" role="alert">{problem}</p>}
        <button className="btn danger" disabled={!noteOk || mut.isPending} onClick={() => mut.mutate('REJECT')}>{mut.isPending ? 'Sending...' : 'Reject and send reason'}</button>
        <button className="btn" disabled={mut.isPending} onClick={() => setMode(null)}>Go back</button>
      </Sheet>
    </>
  );
}

function Locked({ d }: { d: EventDetail }) {
  const { me } = useAuth();
  const a = d.approval!;
  const [msg, setMsg] = useState<string | null>(null);
  const remind = useMutation({ mutationFn: () => post(`/approvals/${d.summary.event_id}/remind`), onSuccess: () => setMsg('Reminder sent.'), onError: (e) => setMsg(e instanceof ApiError ? e.message : 'Could not send the reminder.') });
  const canRemind = !!me && ['analyst', 'admin', 'ops_manager', 'head_scm', 'cfo'].includes(me.role);
  return (
    <div className="actionbar" role="region" aria-label="Decision">
      <div className="in">
        <div className="row spread"><Chip tone="warn">Needs {shortLevel(a.required_level)}</Chip><span className="muted" style={{ fontSize: 13 }}>You cannot decide this one</span></div>
        {canRemind && <button className="btn" disabled={remind.isPending} onClick={() => remind.mutate()}>{remind.isPending ? 'Sending...' : 'Remind'}</button>}
        <p className="hint" role="status" style={{ minHeight: 18 }}>{msg ?? a.cannot_decide_reason}</p>
      </div>
    </div>
  );
}

function Body({ d }: { d: EventDetail }) {
  const { me } = useAuth();
  const [result, setResult] = useState<string | null>(null);
  const s = d.summary; const a = d.approval;
  if (!a) return <div className="appr"><p>This record has no approval step. <Link className="btn link" to={`/disruptions/${s.event_id}`}>Open the record</Link></p></div>;
  const openState = a.status === 'PENDING' || a.status === 'ESCALATED';
  const riskPart = [...d.parts].filter((p) => p.action === 'RFQ').sort((x, y) => x.days_of_cover - y.days_of_cover)[0] ?? d.parts[0];
  const suppliers = new Set(d.rfqs.map((r) => r.supplier_id)).size;
  const final = statusLabel(s.status, { level: a.current_level, name: a.decided_by_name, at: a.decided_at, reason: a.decision_note });
  return (
    <div className="appr">
      <Link to="/approvals" className="muted" style={{ fontSize: 13 }}>&larr; Approvals</Link>
      <div className="eyebrow mono" style={{ marginTop: 14 }}>{s.event_id}</div>
      <h1 style={{ fontSize: 'clamp(26px, 7vw, 36px)' }}>{s.title}</h1>
      <div className="chips" style={{ marginTop: 14 }}><SeverityChip severity={s.severity} /><StatusChip e={s} approval={a} /></div>
      {result && <div className="status-line" role="status" style={{ marginTop: 18, borderColor: 'var(--accent-line)' }}>{result}</div>}
      <div className="total" aria-label={`Total ${formatInr(s.total_inr)}`}>{formatInrCompact(s.total_inr)}</div>
      <div className="muted">{formatInr(s.total_inr)} across {d.rfqs.length} {d.rfqs.length === 1 ? 'RFQ' : 'RFQs'} to {suppliers} {suppliers === 1 ? 'supplier' : 'suppliers'}. Held until approved.</div>
      <div className="block" style={{ marginTop: 22 }}>
        <h2>What happened</h2>
        <div style={{ display: 'grid', gap: 18 }}>
          <StoryCard story={d.story} />
          <NewsCard news={d.summary.news} eventId={s.event_id} />
        </div>
        <details className="fold" style={{ marginTop: 14 }}><summary>Full brief</summary><p style={{ whiteSpace: 'pre-line' }}>{d.brief}</p></details>
      </div>
      <div className="block"><h2>Why you</h2>
        <p>The total of {formatInr(s.total_inr)} needs <b>{shortLevel(a.required_level)}</b> approval under SOP-SC-014 section 5.{me?.approver_level && ` You are signed in as ${shortLevel(me.approver_level)}.`} The window is {a.window_hours} hours{openState && <>, <Countdown deadline={a.deadline_at} seconds={a.seconds_left} /> left</>}, {a.next_step}</p>
      </div>
      {riskPart && <div className="block"><h2>Biggest risk</h2>
        <p><span className="mono">{riskPart.part_id}</span> {riskPart.part_name} has only <b className="num">{riskPart.days_of_cover} days</b> of cover{riskPart.delay_days != null && <>, against a {riskPart.delay_days}-day delay</>}. {d.contingency[0]}</p></div>}
      <details className="fold"><summary>RFQs ({d.rfqs.length})</summary>
        <div style={{ display: 'grid', gap: 10 }}>{d.rfqs.map((r) => <div key={r.part_id} className="row spread" style={{ borderBottom: '1px solid var(--line)', paddingBottom: 8 }}><span><span className="mono">{r.part_id}</span> <span className="muted">{formatNum(r.quantity)} @ {formatInr(r.unit_price_inr)}</span><br /><span className="muted" style={{ fontSize: 12 }}>{r.supplier_name}</span></span><span className="num">{formatInr(r.est_value_inr)}</span></div>)}</div></details>
      <details className="fold"><summary>Evidence and clauses</summary>
        <ul style={{ paddingLeft: 18 }}>{d.evidence.sources.map((x) => <li key={x}>{x}</li>)}</ul>
        <p className="mono muted" style={{ marginTop: 10 }}>{d.evidence.citations.map((c) => `${c.document} ${c.clause} p.${c.page}`).join(' | ')}</p>
        <p style={{ marginTop: 10 }}><Link className="btn link" to={`/disruptions/${s.event_id}`}>Open the full record</Link></p></details>
      {!openState && (
        <div className="status-line" style={{ marginTop: 20 }}>{final}{a.decided_at && <div className="muted" style={{ fontSize: 13, marginTop: 4 }}>{formatDateTime(a.decided_at)}</div>}</div>
      )}
      {openState && (a.can_decide ? <Decision d={d} onDone={setResult} /> : <Locked d={d} />)}
      <div style={{ height: openState ? 150 : 0 }} />
    </div>
  );
}

export function ApprovalScreen() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ['event', id], queryFn: () => get<EventDetail>(`/events/${id}`), refetchInterval: 20000 });
  return <div className="page" style={{ paddingTop: 28 }}><Q q={q} skeleton={3}>{(d) => <Body d={d} />}</Q></div>;
}
