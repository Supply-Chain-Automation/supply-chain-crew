import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, get, post, streamRun } from '../api/client';
import { useAuth } from '../api/auth';
import type { CoverageRow, RunEvent, RunSummary } from '../api/types';
import { Chip, EmptyState, PageHead, Q } from '../components/ui';
import { formatDateTime, formatTime } from '../lib/format';
import { familyLabel } from '../lib/status';
import { Link } from 'react-router-dom';

function Trace({ run }: { run: RunSummary }) {
  const qc = useQueryClient();
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [lost, setLost] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setEvents([]); setLost(false);
    const add = (e: RunEvent) => setEvents((p) => (p.some((x) => x.seq === e.seq) ? p : [...p, e].sort((a, b) => a.seq - b.seq)));
    if (run.status !== 'RUNNING' && run.status !== 'QUEUED') {
      get<RunEvent[]>(`/runs/${run.id}/events`).then((l) => setEvents(l)).catch(() => setLost(true));
      return;
    }
    return streamRun(run.id, add, () => { qc.invalidateQueries({ queryKey: ['runs'] }); qc.invalidateQueries({ queryKey: ['coverage'] }); qc.invalidateQueries({ queryKey: ['overview'] }); }, () => setLost(true));
  }, [run.id, run.status, qc]);
  useEffect(() => { const b = box.current; if (b) b.scrollTop = b.scrollHeight; }, [events.length]);
  const running = run.status === 'RUNNING' || run.status === 'QUEUED';
  return (
    <div>
      <div className="trace" ref={box} tabIndex={0} role="log" aria-live={running ? 'polite' : 'off'} aria-label="Run trace">
        {events.length === 0 && <div className="ln"><span /><span /><span className="muted">{lost ? 'The live trace was interrupted. Reload to see what was recorded.' : running ? 'Waiting for the first step...' : 'No steps were recorded for this run.'}</span></div>}
        {events.map((e) => (
          <div key={e.seq} className={`ln ${e.level}`}>
            <span className="faint">{formatTime(e.ts).replace(' IST', '')}</span>
            <span className="k">{e.kind === 'recovery' ? 'Recovered' : e.kind}</span>
            <span>{e.family && <span className="faint">[{familyLabel(e.family)}] </span>}{e.text}</span>
          </div>
        ))}
      </div>
      {lost && events.length > 0 && <p className="errtext" role="alert" style={{ marginTop: 8 }}>The live trace was interrupted. The run continues on the server.</p>}
    </div>
  );
}

const RESULT: Record<CoverageRow['result'], { label: string; tone: 'ok' | 'neutral' | 'warn' | 'gold' }> = {
  EVENTS: { label: 'Events found', tone: 'gold' }, UNCONFIRMED: { label: 'Unconfirmed report', tone: 'warn' }, NOTHING: { label: 'Nothing found', tone: 'ok' }, UNAVAILABLE: { label: 'Could not check', tone: 'warn' },
};

function Coverage({ run, busy, onRecheck }: { run: RunSummary; busy: boolean; onRecheck: (focus: string) => void }) {
  const q = useQuery({ queryKey: ['coverage', run.id], queryFn: () => get<CoverageRow[]>(`/runs/${run.id}/coverage`), refetchInterval: run.status === 'RUNNING' ? 4000 : false });
  return (
    <Q q={q} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No coverage yet">Coverage appears as each family is searched.</EmptyState>}>
      {(rows) => {
        const bad = rows.filter((r) => r.result === 'UNAVAILABLE').length;
        return (
          <>
            <p className="muted" style={{ marginBottom: 14 }} role="status">{bad ? `${bad} of ${rows.length} areas could not be checked. They are unknown, not clear.` : `All ${rows.length} areas were checked.`}</p>
            <div className="cov">
              {rows.map((r) => (
                <div key={r.family} className={`r ${r.result === 'UNAVAILABLE' ? 'bad' : ''}`}>
                  <div>
                    <div style={{ fontFamily: 'var(--f-display)', fontSize: 17 }}>{familyLabel(r.family)}</div>
                    <div className="muted" style={{ fontSize: 13 }}>
                      {r.result === 'UNAVAILABLE' ? 'The search could not run, so we do not know if anything is happening here.' : r.result === 'NOTHING' ? `Nothing found after ${r.searches} searches and ${r.sources_read} sources read.` : `${r.events} event${r.events === 1 ? '' : 's'} from ${r.sources_read} sources.`}
                    </div>
                  </div>
                  <div className="row">
                    <Chip tone={RESULT[r.result].tone}>{RESULT[r.result].label}</Chip>
                    {(r.result === 'UNAVAILABLE' || r.result === 'UNCONFIRMED') && <button className="btn sm" disabled={busy} onClick={() => onRecheck(familyLabel(r.family))} aria-label={`Re-check ${familyLabel(r.family)}`}>Re-check</button>}
                  </div>
                </div>
              ))}
            </div>
          </>
        );
      }}
    </Q>
  );
}

export function RunCenter() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const canRun = me?.role === 'analyst' || me?.role === 'admin';
  const runs = useQuery({ queryKey: ['runs'], queryFn: () => get<RunSummary[]>('/runs'), refetchInterval: 8000 });
  const [sel, setSel] = useState<string | null>(null);
  const [focus, setFocus] = useState(''); const [replay, setReplay] = useState(false); const [fail, setFail] = useState(false);
  const [msg, setMsg] = useState<{ text: string; runId?: string } | null>(null);
  const active = runs.data?.find((r) => r.status === 'RUNNING' || r.status === 'QUEUED');
  const current = runs.data?.find((r) => r.id === sel) ?? active ?? runs.data?.[0];
  const start = useMutation({
    mutationFn: (b: { focus: string; replay: boolean; fail: boolean }) => post<RunSummary>('/runs', { focus: b.focus || undefined, mode: b.replay ? 'replay' : 'live', simulate_search_failure: b.fail || undefined }),
    onSuccess: (r) => { setMsg(null); setSel(r.id); qc.invalidateQueries({ queryKey: ['runs'] }); },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) { const r = e.body as Partial<RunSummary> | null; setMsg({ text: 'A run is already in progress. Only one runs at a time. Watch it below.', runId: r?.id }); if (r?.id) setSel(r.id); qc.invalidateQueries({ queryKey: ['runs'] }); }
      else setMsg({ text: e instanceof ApiError ? e.message : 'Could not start the run.' });
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); start.mutate({ focus: focus.trim(), replay, fail }); };
  const running = !!active;
  return (
    <div className="page">
      <PageHead eyebrow="Run Center" title="Scan for disruptions" lede="A run searches every disruption family, measures ERP exposure and routes any buy for approval. One run at a time." />
      {!canRun && <div className="status-line" style={{ marginBottom: 24 }}>You can watch runs here. Starting one needs an analyst or admin account.</div>}
      <form className="card" onSubmit={submit} style={{ display: 'grid', gap: 4 }}>
        <div className="field"><label htmlFor="focus">Focus (optional)</label><input id="focus" type="text" value={focus} onChange={(e) => setFocus(e.target.value)} placeholder="For example: Taiwan ports, or supplier S201" disabled={!canRun} />
          <span className="hint">Leave empty to scan every family. A focus puts that topic first.</span></div>
        <fieldset style={{ border: 0, padding: 0, margin: '0 0 12px' }}><legend className="hint" style={{ marginBottom: 6 }}>Demo options</legend>
          <label className="check"><input type="checkbox" checked={replay} onChange={(e) => setReplay(e.target.checked)} disabled={!canRun} /> Replay saved news instead of searching live</label>
          <label className="check"><input type="checkbox" checked={fail} onChange={(e) => setFail(e.target.checked)} disabled={!canRun} /> Simulate a search failure to show recovery</label></fieldset>
        <div className="row"><button className="btn primary" disabled={!canRun || running || start.isPending}>{start.isPending ? 'Starting...' : running ? 'A run is in progress' : 'Start run'}</button>
          {(replay || fail) && <Chip tone="gold">Demo run</Chip>}</div>
        {msg && <p className="errtext" role="alert" style={{ marginTop: 10 }}>{msg.text}</p>}
      </form>

      <Q q={runs} isEmpty={(d) => d.length === 0} empty={<section className="section"><EmptyState title="No runs yet">Start the first run above. Results, the live trace and coverage will appear here.</EmptyState></section>}>
        {(list) => current && (
          <>
            <section className="section" aria-labelledby="h-trace">
              <div className="row spread"><h2 id="h-trace" style={{ marginBottom: 0 }}>Live trace</h2>
                <div className="row"><Chip tone={current.status === 'RUNNING' ? 'warn' : current.status === 'SUCCEEDED' ? 'ok' : current.status === 'FAILED' ? 'danger' : 'neutral'}>{current.status === 'RUNNING' ? 'Running' : current.status.charAt(0) + current.status.slice(1).toLowerCase()}</Chip>
                  {current.demo && <Chip tone="gold">Demo</Chip>}<span className="muted" style={{ fontSize: 13 }}>{current.mode} &middot; {formatDateTime(current.started_at)}</span></div></div>
              <div style={{ marginTop: 14 }}><Trace run={current} /></div>
              {current.summary && <p style={{ marginTop: 12 }}>{current.summary} {current.event_id && <Link className="btn link" to={`/disruptions/${current.event_id}`}>Open record</Link>}</p>}
              {current.error && <p className="errtext" role="alert" style={{ marginTop: 12 }}>This run failed: {current.error}</p>}
            </section>
            <section className="section" aria-labelledby="h-cov"><h2 id="h-cov">Coverage</h2>
              <Coverage run={current} busy={running || start.isPending || !canRun} onRecheck={(f) => start.mutate({ focus: f, replay: false, fail: false })} /></section>
            {list.length > 1 && <section className="section"><h2>Earlier runs</h2>
              <div className="filters">{list.map((r) => <button key={r.id} className="pill" aria-pressed={current.id === r.id} onClick={() => setSel(r.id)}>{formatDateTime(r.started_at)}</button>)}</div></section>}
          </>
        )}
      </Q>
    </div>
  );
}
