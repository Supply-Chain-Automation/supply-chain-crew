import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { get, qsOf } from '../api/client';
import type { AuditItem } from '../api/types';
import { EmptyState, PageHead, Q } from '../components/ui';
import { formatDateTime } from '../lib/format';

export function AuditPage() {
  const [text, setText] = useState('');
  const [ev, setEv] = useState('');
  const params = { q: text.trim(), event_id: ev.trim() };
  const q = useQuery({ queryKey: ['audit', params], queryFn: () => get<{ items: AuditItem[] }>(`/audit${qsOf(params)}`), placeholderData: (p) => p });
  return (
    <div className="page">
      <PageHead eyebrow="Audit" title="Who did what, and when" lede="One merged timeline across every record, newest first." right={<a className="btn" href={`/api/audit/export.csv${qsOf(params)}`} download>Export CSV</a>} />
      <div className="row" style={{ marginBottom: 20 }}>
        <div style={{ flex: '1 1 240px' }}><label className="sr" htmlFor="aq">Search audit</label><input id="aq" type="search" placeholder="Search text or person" value={text} onChange={(e) => setText(e.target.value)} /></div>
        <div style={{ flex: '0 1 200px' }}><label className="sr" htmlFor="ae">Event id</label><input id="ae" type="text" placeholder="Event id, e.g. DD-0412" value={ev} onChange={(e) => setEv(e.target.value)} /></div>
      </div>
      <Q q={q} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No audit entries match">Clear the filters to see the full trail.</EmptyState>}>
        {(d) => <div className="tablewrap"><table>
          <thead><tr><th>When (IST)</th><th>Record</th><th>Kind</th><th>Who</th><th>What</th></tr></thead>
          <tbody>{d.items.map((a, i) => <tr key={i}><td className="num" style={{ whiteSpace: 'nowrap' }}>{formatDateTime(a.ts)}</td><td><Link className="mono" to={`/disruptions/${a.event_id}`} style={{ color: 'var(--accent)' }}>{a.event_id}</Link></td><td><span className="chip">{a.kind}</span></td><td>{a.actor}</td><td>{a.text}</td></tr>)}</tbody>
        </table></div>}
      </Q>
    </div>
  );
}
