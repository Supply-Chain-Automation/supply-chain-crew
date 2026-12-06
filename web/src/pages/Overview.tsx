import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { get } from '../api/client';
import { useAuth } from '../api/auth';
import type { CoverageRow, Overview } from '../api/types';
import { EventRow } from '../components/EventRow';
import { Chip, Countdown, EmptyState, PageHead, Q, SeverityChip, Stat } from '../components/ui';
import { formatDateTime, formatInr, formatRelative } from '../lib/format';
import { familyLabel, shortLevel } from '../lib/status';

/** Empty copy that never claims "no disruptions" when a family could not be checked. */
export function NoDisruptions({ runId }: { runId: string | null | undefined }) {
  const cov = useQuery({ queryKey: ['coverage', runId], queryFn: () => get<CoverageRow[]>(`/runs/${runId}/coverage`), enabled: !!runId });
  if (!runId) return <EmptyState title="No scan has run yet">Start a run from the Run Center. Until a scan has finished, we cannot say whether anything is happening.</EmptyState>;
  if (cov.isPending) return <EmptyState title="Checking coverage">Looking at what the last scan covered.</EmptyState>;
  const bad = (cov.data ?? []).filter((c) => c.result === 'UNAVAILABLE');
  if (cov.isError || bad.length) {
    return (
      <EmptyState title="Nothing found in the areas we could check">
        {cov.isError ? 'We could not read what the last scan covered, so this is not an all-clear.' : `Could not check: ${bad.map((b) => familyLabel(b.family)).join(', ')}. Treat these as unknown, not as clear.`}
      </EmptyState>
    );
  }
  return <EmptyState title="No disruptions found">Every area was checked in the last scan and none has news that affects supply.</EmptyState>;
}

function Health({ h }: { h: Overview['health'] }) {
  const t = (s: string) => (s === 'ok' ? 'ok' : s === 'fallback' ? 'warn' : 'danger');
  return (
    <div className="chips">
      <Chip tone={t(h.database)}>Database {h.database}</Chip>
      <Chip tone={t(h.workflows)}>Workflows {h.workflows}</Chip>
      <Chip tone={t(h.search)}>Search {h.search === 'fallback' ? 'on fallback provider' : h.search}</Chip>
    </div>
  );
}

export function OverviewPage() {
  const { me } = useAuth();
  const q = useQuery({ queryKey: ['overview'], queryFn: () => get<Overview>('/overview'), refetchInterval: 30000 });
  const first = me?.name.split(' ')[0] ?? '';
  return (
    <div className="page">
      <PageHead eyebrow="Overview" title={`Good day, ${first}`} lede="What is happening to supply, what it puts at risk, and who has to decide." />
      <Q q={q} skeleton={4}>
        {(o) => {
          const mineOpen = o.banner && me?.approver_level;
          return (
            <>
              {o.banner && (
                <div className="banner" role="status">
                  <div>
                    <div className="eyebrow">Waiting on {mineOpen ? 'you or your level' : 'an approver'}</div>
                    <div className="t" style={{ marginTop: 6 }}>{o.banner.text}</div>
                    <div className="row muted" style={{ marginTop: 8, fontSize: 13 }}>
                      <SeverityChip severity={o.banner.level} />
                      <span className="num">{formatInr(o.banner.total_inr)}</span><span>Time left <Countdown seconds={o.banner.seconds_left} /></span>
                    </div>
                  </div>
                  <Link className="btn primary" to={mineOpen ? `/approvals/${o.banner.event_id}` : `/disruptions/${o.banner.event_id}`}>{mineOpen ? 'Review and decide' : 'Open record'}</Link>
                </div>
              )}
              <div className="grid c4">
                <Stat k="Active disruptions" v={o.counts.active_disruptions} />
                <Stat k="Awaiting decision" v={o.counts.awaiting_decision} gold={o.counts.awaiting_decision > 0} />
                <Stat k="Parts below trigger" v={o.counts.parts_below_trigger} s="cover under delay plus 5 days" />
                <Stat k="Earliest stock-out" v={o.counts.earliest_stockout_days != null ? `${o.counts.earliest_stockout_days} d` : '\u2014'} s={o.counts.earliest_stockout_part ?? 'no part at risk'} />
              </div>

              <section className="section" aria-labelledby="h-active">
                <h2 id="h-active">Active disruptions</h2>
                {o.events.length === 0 ? <NoDisruptions runId={o.last_run?.id} /> : <div className="list">{o.events.map((e) => <EventRow key={e.event_id} e={e} to={`/disruptions/${e.event_id}`} />)}</div>}
              </section>

              <section className="section" aria-labelledby="h-parts">
                <h2 id="h-parts">Parts at risk, lowest cover first</h2>
                {o.parts_at_risk.length === 0 ? <EmptyState title="No part is below its trigger">Cover is above delay plus buffer for every part tied to an active disruption.</EmptyState> : (
                  <div className="tablewrap"><table>
                    <thead><tr><th>Part</th><th className="r">Cover</th><th className="r">Trigger</th><th>Action</th><th>Backups</th></tr></thead>
                    <tbody>{o.parts_at_risk.map((p) => {
                      const trig = (p.delay_days ?? 0) + p.buffer_days;
                      const pct = Math.min(100, (p.days_of_cover / Math.max(trig, p.days_of_cover, 1)) * 100);
                      return (
                        <tr key={p.part_id}>
                          <td><span className="mono">{p.part_id}</span><div className="muted" style={{ fontSize: 13 }}>{p.part_name}</div></td>
                          <td className="r num"><b style={{ fontFamily: 'var(--f-display)', fontSize: 20, fontWeight: 400 }}>{p.days_of_cover} d</b><div className="cover-bar"><i className={p.days_of_cover < trig ? (p.days_of_cover < trig / 2 ? 'danger' : 'warn') : ''} style={{ width: `${pct}%` }} /></div></td>
                          <td className="r num">{p.delay_days != null ? `${trig} d` : '\u2014'}</td>
                          <td><Chip tone={p.action === 'RFQ' ? 'warn' : 'neutral'}>{p.action === 'RFQ' ? 'RFQ drafted' : p.action === 'WATCH' ? 'Watch' : p.action === 'REVIEW' ? 'Needs review' : 'No action'}</Chip></td>
                          <td className="num">{p.eligible_backups}</td>
                        </tr>
                      );
                    })}</tbody>
                  </table></div>
                )}
              </section>

              <section className="section" aria-labelledby="h-sys">
                <h2 id="h-sys">System</h2>
                <div className="card">
                  <div className="row spread">
                    <div className="muted">
                      Last scan {o.last_run ? <>{formatRelative(o.last_run.started_at)} ({o.last_run.status.toLowerCase()})</> : 'never'} &middot; Next scan {o.next_scan_at ? formatDateTime(o.next_scan_at) : 'not scheduled'}
                    </div>
                    <Health h={o.health} />
                  </div>
                  {o.health.search !== 'ok' && <p className="hint" style={{ marginTop: 10 }}>Search is {o.health.search === 'fallback' ? 'using a fallback provider, so coverage may be thinner than usual' : 'down, so new news cannot be read'}.</p>}
                  {me?.approver_level && <p className="hint" style={{ marginTop: 6 }}>You decide at {shortLevel(me.approver_level)} level.</p>}
                </div>
              </section>
            </>
          );
        }}
      </Q>
    </div>
  );
}
