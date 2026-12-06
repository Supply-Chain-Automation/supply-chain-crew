import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { get } from '../api/client';
import type { EventList, EventStatus, Family } from '../api/types';
import { EventRow } from '../components/EventRow';
import { EmptyState, PageHead, Q } from '../components/ui';
import { FAMILIES, familyLabel } from '../lib/status';
import { NoDisruptions } from './Overview';

const STATUS_FILTER: Partial<Record<EventStatus, string>> = {
  WAITING_APPROVAL: 'Waiting on an approver', ESCALATED: 'Escalated', HELD: 'Held, nothing released', APPROVED_RELEASED: 'Approved, RFQs released',
  REJECTED: 'Rejected', NO_ACTION: 'Material event, no action needed', BACKUP_WEAKENED: 'Backup weakened, no RFQ needed',
  UNCONFIRMED: 'Unconfirmed, 1 source', ANALYST_REVIEW: 'Needs analyst review', QUEUED: 'Waiting to deliver', DEAD: 'Delivery failed',
};
const STATUSES = Object.keys(STATUS_FILTER) as EventStatus[];

export function DisruptionsPage() {
  const [fam, setFam] = useState<Family | 'ALL' | 'NONE'>('ALL');
  const [st, setSt] = useState<EventStatus | ''>('');
  const [text, setText] = useState('');
  const q = useQuery({ queryKey: ['events'], queryFn: () => get<EventList>('/events') });
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    (q.data?.items ?? []).forEach((e) => { const k = e.family ?? 'NONE'; c[k] = (c[k] ?? 0) + 1; });
    return c;
  }, [q.data]);
  const total = q.data?.items.length ?? 0;
  const items = (q.data?.items ?? []).filter((e) =>
    (fam === 'ALL' || (fam === 'NONE' ? e.family == null : e.family === fam)) && (!st || e.status === st) &&
    (!text || `${e.title} ${e.scope?.label ?? ''} ${e.event_id}`.toLowerCase().includes(text.toLowerCase())));
  const tabs: { id: Family | 'ALL' | 'NONE'; label: string; n: number }[] = [
    { id: 'ALL', label: 'All', n: total },
    ...FAMILIES.map((f) => ({ id: f, label: familyLabel(f), n: counts[f] ?? 0 })).filter((t) => t.n > 0 || fam === t.id),
    ...(counts.NONE ? [{ id: 'NONE' as const, label: 'Unclassified', n: counts.NONE }] : []),
  ];
  return (
    <div className="page">
      <PageHead eyebrow="Disruptions" title="Everything that can hit supply" lede="Material events are kept even when no buy is needed. Unconfirmed and no-action records stay visible so nothing is silently dropped." />
      <Q q={q} empty={<NoDisruptions runId={null} />} isEmpty={(d) => d.items.length === 0}>
        {() => (
          <>
            <div className="filters" role="group" aria-label="Filter by family">
              {tabs.map((t) => <button key={t.id} className="pill" aria-pressed={fam === t.id} onClick={() => setFam(t.id)}>{t.label}<span className="n">{t.n}</span></button>)}
            </div>
            <div className="row" style={{ marginBottom: 20 }}>
              <div style={{ flex: '1 1 220px' }}><label className="sr" htmlFor="srch">Search disruptions</label><input id="srch" type="search" placeholder="Search title, lane, supplier" value={text} onChange={(e) => setText(e.target.value)} /></div>
              <div style={{ flex: '0 1 280px' }}><label className="sr" htmlFor="stf">Status</label>
                <select id="stf" value={st} onChange={(e) => setSt(e.target.value as EventStatus | '')}>
                  <option value="">Any status</option>
                  {STATUSES.map((s) => <option key={s} value={s}>{STATUS_FILTER[s]}</option>)}
                </select></div>
            </div>
            {items.length === 0 ? <EmptyState title="Nothing matches these filters" action={<button className="btn" onClick={() => { setFam('ALL'); setSt(''); setText(''); }}>Clear filters</button>}>Try another family or status. The records are still there.</EmptyState>
              : <div className="list">{items.map((e) => <EventRow key={e.event_id} e={e} to={`/disruptions/${e.event_id}`} />)}</div>}
          </>
        )}
      </Q>
    </div>
  );
}
