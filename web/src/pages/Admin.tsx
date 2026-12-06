import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, get, post } from '../api/client';
import type { DlqRow, HealthCheck, RouteRow } from '../api/types';
import { Chip, EmptyState, PageHead, Q } from '../components/ui';
import { formatDateTime } from '../lib/format';
import { statusLabel } from '../lib/status';

function Routes() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['routes'], queryFn: () => get<{ items: RouteRow[] }>('/admin/routes') });
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  const save = useMutation({ mutationFn: (b: { recipient: string; email: string }) => api('PUT', '/admin/routes', b), onSuccess: () => { setErr(null); qc.invalidateQueries({ queryKey: ['routes'] }); }, onError: (e) => setErr(e instanceof ApiError ? e.message : 'Could not save.') });
  const del = useMutation({ mutationFn: (r: string) => api('DELETE', `/admin/routes?recipient=${encodeURIComponent(r)}`), onSuccess: () => qc.invalidateQueries({ queryKey: ['routes'] }) });
  return (
    <Q q={q} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No email routes">No recipients are defined.</EmptyState>}>
      {(d) => (
        <div className="list">{d.items.map((r) => {
          const v = edit[r.recipient] ?? r.email ?? '';
          return (
            <div className="item" key={r.recipient}>
              <div className="row spread"><div className="title mono" style={{ fontSize: 15 }}>{r.recipient}</div>{r.configured ? <Chip tone="ok">Configured</Chip> : <Chip tone="warn">No email set, approvals cannot reach this level</Chip>}</div>
              <div className="row" style={{ flexWrap: 'wrap' }}>
                <div style={{ flex: '1 1 240px' }}><label className="sr" htmlFor={`r-${r.recipient}`}>Email for {r.recipient}</label><input id={`r-${r.recipient}`} type="email" value={v} onChange={(e) => setEdit({ ...edit, [r.recipient]: e.target.value })} placeholder="name@company.com" /></div>
                <button className="btn primary sm" disabled={!v.includes('@') || save.isPending} onClick={() => save.mutate({ recipient: r.recipient, email: v })}>Save</button>
                {r.configured && <button className="btn sm" onClick={() => del.mutate(r.recipient)}>Remove</button>}
              </div>
            </div>);
        })}{err && <p className="errtext" role="alert" style={{ padding: 16 }}>{err}</p>}</div>
      )}
    </Q>
  );
}

export function AdminPage() {
  const qc = useQueryClient();
  const health = useQuery({ queryKey: ['health'], queryFn: () => get<{ checks: HealthCheck[] }>('/admin/health'), refetchInterval: 30000 });
  const dlq = useQuery({ queryKey: ['dlq'], queryFn: () => get<{ items: DlqRow[] }>('/admin/dlq') });
  const retry = useMutation({ mutationFn: (id: string) => post(`/admin/dlq/${id}/retry`), onSuccess: () => qc.invalidateQueries({ queryKey: ['dlq'] }) });
  return (
    <div className="page">
      <PageHead eyebrow="Admin" title="System health" lede="Checks, who gets approval emails, and deliveries that failed." />
      <section aria-labelledby="h1h"><h2 id="h1h">Health</h2>
        <Q q={health} isEmpty={(d) => d.checks.length === 0} empty={<EmptyState title="No health checks reported">The server returned no checks.</EmptyState>}>
          {(d) => <div className="grid c2">{d.checks.map((c) => <div className="card" key={c.name}><div className="row spread"><b style={{ fontFamily: 'var(--f-display)', fontWeight: 500, fontSize: 18 }}>{c.name}</b><Chip tone={c.status === 'ok' ? 'ok' : c.status === 'warn' ? 'warn' : 'danger'}>{c.status === 'ok' ? 'Healthy' : c.status === 'warn' ? 'Degraded' : 'Down'}</Chip></div><p className="muted" style={{ marginTop: 8 }}>{c.detail}</p><p className="hint" style={{ marginTop: 4 }}>Checked {formatDateTime(c.checked_at)}</p></div>)}</div>}
        </Q></section>
      <section className="section" aria-labelledby="h2r"><h2 id="h2r">Email routes</h2><Routes /></section>
      <section className="section" aria-labelledby="h3d"><h2 id="h3d">Failed deliveries</h2>
        <Q q={dlq} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No failed deliveries">Every approval email and webhook has gone through.</EmptyState>}>
          {(d) => <div className="list">{d.items.map((r) => (
            <div className="item" key={r.id}>
              <div className="row spread"><div><span className="mono">{r.event_id}</span> <Chip tone={r.status === 'DEAD' ? 'danger' : 'warn'}>{statusLabel(r.status === 'DEAD' ? 'DEAD' : 'QUEUED')}</Chip></div><button className="btn sm" disabled={retry.isPending} onClick={() => retry.mutate(r.id)}>{retry.isPending && retry.variables === r.id ? 'Retrying...' : 'Retry'}</button></div>
              <div className="meta"><span>{r.attempts} attempts</span>{r.next_retry_at && <span>Next try {formatDateTime(r.next_retry_at)}</span>}{r.last_error && <span>{r.last_error}</span>}</div>
            </div>))}</div>}
        </Q></section>
    </div>
  );
}
