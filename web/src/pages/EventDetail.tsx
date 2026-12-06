import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { get } from '../api/client';
import type { EventDetail, PartRow } from '../api/types';
import { Chip, ErrorState, NewsCard, FamilyChip, Q, ScopeChip, SeverityChip, StatusChip, StoryCard, Tabs, Why, Stat, EmptyState } from '../components/ui';
import { formatDateTime, formatInr, formatInrCompact, formatNum } from '../lib/format';
import { shortLevel, statusLabel } from '../lib/status';
import { ApiError } from '../api/client';

type Tab = 'summary' | 'parts' | 'rfqs' | 'contingency' | 'evidence' | 'timeline';

const ACTION_LABEL: Record<PartRow['action'], string> = { RFQ: 'RFQ drafted', WATCH: 'On watch', NONE: 'No action', REVIEW: 'Needs analyst review' };

function PartCard({ p }: { p: PartRow }) {
  const trig = p.delay_days != null ? p.delay_days + p.buffer_days : null;
  return (
    <div className="card" style={{ display: 'grid', gap: 12 }}>
      <div className="row spread" style={{ alignItems: 'flex-start' }}>
        <div><span className="mono">{p.part_id}</span> {p.is_critical && <Chip tone="gold">Critical</Chip>}<div style={{ fontFamily: 'var(--f-display)', fontSize: 18, marginTop: 4 }}>{p.part_name}</div></div>
        <Chip tone={p.action === 'RFQ' ? 'warn' : p.action === 'REVIEW' ? 'danger' : 'neutral'}>{ACTION_LABEL[p.action]}</Chip>
      </div>
      <dl className="kv" style={{ margin: 0 }}>
        <dt>Days of cover</dt><dd className="num">{p.days_of_cover} d</dd>
        <dt>Trigger (delay + buffer)</dt><dd className="num">{trig != null ? `${p.delay_days} + ${p.buffer_days} = ${trig} d` : 'No delay figure yet'}</dd>
        {p.gap_days != null && p.gap_days > 0 && (
          <><dt>Shortfall</dt><dd className="num" style={{ color: 'var(--l2)' }}>{p.gap_days} d ({formatNum(p.shortfall_units)} units @ {formatNum(p.daily_consumption)}/d)</dd></>
        )}
        {p.rfq_qty != null && <><dt>RFQ quantity</dt><dd className="num">{formatNum(p.rfq_qty)} units</dd></>}
        <dt>Eligible backups</dt><dd className="num" style={p.eligible_backups === 0 ? { color: 'var(--l3)' } : undefined}>{p.eligible_backups}{p.eligible_backups === 0 ? ' (none left)' : ''}</dd>
      </dl>
      <Why formula={p.formula} clauses={p.clauses} matchedBy={p.matched_by} erp={p.erp_matched} />
    </div>
  );
}

function Body({ d }: { d: EventDetail }) {
  const [tab, setTab] = useState<Tab>('summary');
  const s = d.summary; const a = d.approval;
  const tabs = [
    { id: 'summary' as const, label: 'Summary' }, { id: 'parts' as const, label: 'Parts', n: d.parts.length }, { id: 'rfqs' as const, label: 'RFQs', n: d.rfqs.length },
    { id: 'contingency' as const, label: 'Contingency', n: d.contingency.length }, { id: 'evidence' as const, label: 'Evidence' }, { id: 'timeline' as const, label: 'Timeline', n: d.timeline.length },
  ];
  const statusText = statusLabel(s.status, { level: a?.current_level, name: a?.decided_by_name, at: a?.decided_at, reason: a?.decision_note });
  return (
    <>
      <Link to="/disruptions" className="muted" style={{ fontSize: 13 }}>&larr; All disruptions</Link>
      <header className="page-head" style={{ marginTop: 14 }}>
        <div className="eyebrow mono">{s.event_id}</div>
        <h1>{s.title}</h1>
        <div className="chips" style={{ marginTop: 16 }}><SeverityChip severity={s.severity} /><StatusChip e={s} approval={a} /><FamilyChip family={s.family} /><ScopeChip scope={s.scope} /></div>
      </header>
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'summary' && (
          <div style={{ display: 'grid', gap: 24 }}>
            <StoryCard story={d.story} />
            <NewsCard news={s.news} eventId={s.event_id} />
            <details className="fold"><summary>Full brief</summary><p style={{ whiteSpace: 'pre-line', maxWidth: '70ch' }}>{d.brief}</p></details>
            <div className="grid c4">
              <Stat k="Assumed delay" v={s.worst_case_delay_days != null && s.worst_case_delay_days > 0 ? `${s.worst_case_delay_days} d` : '\u2014'} s={s.worst_case_delay_days ? 'planning upper-end' : 'no delay figure'} />
              <Stat k="Parts affected" v={s.parts_count} />
              <Stat k="RFQs drafted" v={s.rfq_count} />
              <Stat k="Total" v={s.total_inr > 0 ? formatInrCompact(s.total_inr) : '\u2014'} gold={s.total_inr > 0} s={s.total_inr > 0 ? `${formatInr(s.total_inr)}${s.required_level ? ` · ${shortLevel(s.required_level)}` : ''}` : undefined} />
            </div>
            {s.total_inr > 0 && <Why label="How the total and approver level were set" formula={`Total = sum of quantity x unit price over ${s.rfq_count} RFQs = ${formatInr(s.total_inr)} (${formatInrCompact(s.total_inr)}). Approver level is set by the total.`} clauses={['SOP-SC-014 s5 approval authority']} />}
            <div className="status-line">{statusText}</div>
            {a && a.can_decide && <div><Link className="btn primary" to={`/approvals/${s.event_id}`}>Review and decide</Link></div>}
            {a && !a.can_decide && (a.status === 'PENDING' || a.status === 'ESCALATED') && <p className="muted">{a.cannot_decide_reason} <Link className="btn link" to={`/approvals/${s.event_id}`}>Open approval view</Link></p>}
          </div>
        )}
        {tab === 'parts' && (d.parts.length ? <div className="grid c2">{d.parts.map((p) => <PartCard key={p.part_id} p={p} />)}</div> : <EmptyState title="No parts matched">No ERP part is tied to this event.</EmptyState>)}
        {tab === 'rfqs' && (d.rfqs.length === 0 ? <EmptyState title="No RFQs for this event">{s.status === 'NO_ACTION' ? 'Cover is enough for the expected delay, so no buy is needed.' : s.status === 'BACKUP_WEAKENED' ? 'A backup is weaker, but no RFQ is needed now.' : 'Nothing was drafted.'}</EmptyState> : (
          <div style={{ display: 'grid', gap: 16 }}>
            <div className="tablewrap"><table>
              <thead><tr><th>Part</th><th>Supplier</th><th className="r">Qty</th><th className="r">Unit</th><th className="r">Value</th><th>Status</th></tr></thead>
              <tbody>{d.rfqs.map((r) => (
                <tr key={r.part_id + r.supplier_id}>
                  <td><span className="mono">{r.part_id}</span><div className="muted" style={{ fontSize: 12, maxWidth: 260 }}>{r.justification}</div></td>
                  <td><span className="mono">{r.supplier_id}</span><div className="muted" style={{ fontSize: 13 }}>{r.supplier_name}</div></td>
                  <td className="r num">{formatNum(r.quantity)}</td><td className="r num">{formatInr(r.unit_price_inr)}</td><td className="r num">{formatInr(r.est_value_inr)}</td>
                  <td><Chip tone={r.dispatch_status === 'HELD' ? 'warn' : 'ok'}>{r.dispatch_status === 'HELD' ? 'Held until approved' : r.dispatch_status.charAt(0) + r.dispatch_status.slice(1).toLowerCase()}</Chip></td>
                </tr>))}</tbody>
            </table></div>
            <div className="row spread"><span className="muted">Total</span><span style={{ fontFamily: 'var(--f-display)', fontSize: 28, color: 'var(--accent)' }} className="num">{formatInr(d.rfqs.reduce((t, r) => t + r.est_value_inr, 0))}</span></div>
          </div>
        ))}
        {tab === 'contingency' && (d.contingency.length ? <ul style={{ display: 'grid', gap: 14, paddingLeft: 20, maxWidth: '70ch' }}>{d.contingency.map((c, i) => <li key={i}>{c}</li>)}</ul> : <EmptyState title="No contingency notes">The crew did not add any fallback steps for this event.</EmptyState>)}
        {tab === 'evidence' && (
          <div style={{ display: 'grid', gap: 28 }}>
            <section><h2>Sources read</h2>{d.evidence.sources.length ? <ul style={{ paddingLeft: 20, display: 'grid', gap: 8 }}>{d.evidence.sources.map((x) => {
              const meta = s.news?.sources?.find((n) => n.url === x);
              return <li key={x}><a href={x} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--accent)' }}>{meta?.title ? `${meta.outlet ?? meta.domain}: ${meta.title}` : x} &#8599;</a></li>;
            })}</ul> : <p className="muted">No sources recorded.</p>}</section>
            <section><h2>Policy clauses relied on</h2>{d.evidence.citations.length ? <div className="tablewrap"><table><thead><tr><th>Document</th><th>Clause</th><th className="r">Page</th></tr></thead><tbody>{d.evidence.citations.map((c) => <tr key={c.document + c.clause}><td className="mono">{c.document}</td><td>{c.clause}</td><td className="r num">{c.page}</td></tr>)}</tbody></table></div> : <p className="muted">No clauses cited. This record rests on a single unconfirmed source.</p>}</section>
          </div>
        )}
        {tab === 'timeline' && (
          <ol className="tl">{d.timeline.map((t, i) => <li key={i}><div className="kind">{t.kind}</div><div>{t.text}</div><div className="muted" style={{ fontSize: 13 }}>{t.actor} &middot; {formatDateTime(t.ts)}</div></li>)}</ol>
        )}
      </div>
    </>
  );
}

export function EventDetailPage() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ['event', id], queryFn: () => get<EventDetail>(`/events/${id}`), refetchInterval: 30000 });
  if (q.isError && q.error instanceof ApiError && q.error.status === 404) return <div className="page"><ErrorState error={q.error} /></div>;
  return <div className="page"><Q q={q} skeleton={3}>{(d) => <Body d={d} />}</Q></div>;
}
