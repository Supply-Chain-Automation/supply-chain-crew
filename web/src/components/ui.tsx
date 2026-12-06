import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useMutation, type UseQueryResult } from '@tanstack/react-query';
import type { Approval, EventSummary, Family, News, NewsRefreshResult, Scope, Severity, Story } from '../api/types';
import { ApiError, post } from '../api/client';
import { formatCountdown, formatDate, formatRelative } from '../lib/format';
import { familyLabel, SEVERITY_LABEL, shortLevel, statusLabel, statusTone, type Tone } from '../lib/status';

export function useNow(ms = 15000): number {
  const [n, setN] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setN(Date.now()), ms); return () => clearInterval(t); }, [ms]);
  return n;
}

/** Live countdown. Uses the deadline when known; otherwise counts down from the server-computed seconds. */
export function Countdown({ deadline, seconds }: { deadline?: string | null; seconds?: number | null }) {
  const base = useRef(Date.now());
  const now = useNow(10000);
  if (deadline == null && seconds == null) return null;
  const left = deadline ? Math.floor((new Date(deadline).getTime() - now) / 1000) : (seconds ?? 0) - Math.floor((now - base.current) / 1000);
  return <span className="num" aria-live="off">{formatCountdown(left)}</span>;
}

export function Chip({ tone, children, wrap }: { tone?: Tone | 'l1' | 'l2' | 'l3' | 'gold'; children: ReactNode; wrap?: boolean }) {
  return <span className={`chip ${tone ?? ''} ${wrap ? 'wrap' : ''}`}><span className="pip" aria-hidden="true" /><span>{children}</span></span>;
}
export function SeverityChip({ severity }: { severity: Severity | null }) {
  if (!severity) return <Chip>Severity not set</Chip>;
  return <Chip tone={severity.toLowerCase() as 'l1' | 'l2' | 'l3'}>{SEVERITY_LABEL[severity]}</Chip>;
}
export function FamilyChip({ family }: { family: Family | null }) { return <span className="chip">{familyLabel(family)}</span>; }
export function ScopeChip({ scope }: { scope: Scope | null }) {
  if (!scope) return <span className="chip">Scope not recorded</span>;   // records made before event scope existed
  const k = scope.kind === 'lane' ? 'Lane' : scope.kind === 'supplier' ? 'Supplier' : 'Category';
  return <span className="chip gold">{k}: {scope.label}</span>;
}

/** Status chip for an event, with live countdown for open approvals. */
export function StatusChip({ e, approval }: { e: EventSummary; approval?: Approval | null }) {
  const tone = statusTone(e.status);
  const level = approval?.current_level ?? e.required_level;
  const open = e.status === 'WAITING_APPROVAL' || e.status === 'ESCALATED';
  const dl = approval?.deadline_at ?? e.deadline_at;
  const sec = approval?.seconds_left ?? e.seconds_left;
  const lbl = statusLabel(e.status, {
    level, name: approval?.decided_by_name, at: approval?.decided_at ?? approval?.released_at, reason: approval?.decision_note,
  });
  if (open) {
    const word = e.status === 'ESCALATED' ? 'Escalated to' : 'Waiting on';
    return <Chip tone={tone} wrap>{word} {shortLevel(level)} - <Countdown deadline={dl} seconds={sec} /></Chip>;
  }
  return <Chip tone={tone} wrap>{lbl}</Chip>;
}

export function Skeleton({ n = 3 }: { n?: number }) {
  return <div role="status" aria-label="Loading" style={{ display: 'grid', gap: 12 }}>{Array.from({ length: n }, (_, i) => <div className="skel" key={i} />)}</div>;
}
export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="state"><h3>{title}</h3>{children && <p>{children}</p>}{action}</div>;
}
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof ApiError ? error.message : 'Something went wrong while loading this. Please try again.';
  return (
    <div className="state err" role="alert">
      <h3>This could not be loaded</h3><p>{msg}</p>
      {onRetry && <button className="btn" onClick={onRetry}>Try again</button>}
    </div>
  );
}

/** Loading / error / empty wrapper for a query. */
export function Q<T>({ q, empty, isEmpty, children, skeleton }: {
  q: UseQueryResult<T>; empty?: ReactNode; isEmpty?: (d: T) => boolean; children: (d: T) => ReactNode; skeleton?: number;
}) {
  if (q.isPending) return <Skeleton n={skeleton} />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (isEmpty?.(q.data)) return <>{empty}</>;
  return <>{children(q.data)}</>;
}

export function PageHead({ eyebrow, title, lede, right }: { eyebrow?: string; title: string; lede?: ReactNode; right?: ReactNode }) {
  return (
    <header className="page-head">
      <div className="row spread" style={{ alignItems: 'flex-end' }}>
        <div style={{ minWidth: 0 }}>
          {eyebrow && <div className="eyebrow">{eyebrow}</div>}
          <h1>{title}</h1>
          {lede && <p className="lede">{lede}</p>}
        </div>
        {right}
      </div>
    </header>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string; n?: number }[]; value: T; onChange: (t: T) => void }) {
  const onKey = (e: React.KeyboardEvent) => {
    const i = tabs.findIndex((t) => t.id === value);
    if (e.key === 'ArrowRight') onChange(tabs[(i + 1) % tabs.length].id);
    if (e.key === 'ArrowLeft') onChange(tabs[(i - 1 + tabs.length) % tabs.length].id);
  };
  return (
    <div className="tabs" role="tablist" onKeyDown={onKey}>
      {tabs.map((t) => (
        <button key={t.id} role="tab" id={`tab-${t.id}`} aria-selected={value === t.id} aria-controls={`panel-${t.id}`} tabIndex={value === t.id ? 0 : -1} onClick={() => onChange(t.id)}>
          {t.label}{t.n != null && <span className="n">{t.n}</span>}
        </button>
      ))}
    </div>
  );
}

/** Confirm sheet using the native dialog element (focus trap and Escape come free). */
export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current; if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className="sheet" onClose={onClose} aria-labelledby="sheet-title">
      <div className="in"><h3 id="sheet-title">{title}</h3>{open && children}</div>
    </dialog>
  );
}

/** Expandable "how was this computed" block. */
export function Why({ label = 'How this was computed', formula, clauses, matchedBy, erp }: { label?: string; formula: string; clauses: string[]; matchedBy?: string; erp?: boolean }) {
  const [o, setO] = useState(false);
  const id = useRef(`xp-${Math.random().toString(36).slice(2, 8)}`).current;
  return (
    <div className="xp">
      <button aria-expanded={o} aria-controls={id} onClick={() => setO(!o)}><span>{label}</span><span aria-hidden="true">{o ? '\u2212' : '+'}</span></button>
      {o && (
        <div className="body" id={id}>
          <div className="formula">{formula}</div>
          <div>Clauses: {clauses.map((c) => <span className="mono" key={c} style={{ marginRight: 10 }}>{c}</span>)}</div>
          {matchedBy && <div>Matched by <b style={{ color: 'var(--text)' }}>{matchedBy}</b>{erp != null && (erp ? <span className="tick"> &middot; ERP-matched &#10003;</span> : <span> &middot; not found in ERP</span>)}</div>}
        </div>
      )}
    </div>
  );
}

export function Stat({ k, v, s, gold }: { k: string; v: ReactNode; s?: ReactNode; gold?: boolean }) {
  return <div className="stat"><div className="k">{k}</div><div className={`v ${gold ? 'gold' : ''}`}>{v}</div>{s && <div className="s">{s}</div>}</div>;
}

/** Plain-English story explaining what happened, operational impact, mitigation, approval, and heavy numbers. */
export function StoryCard({ story }: { story?: Story }) {
  if (!story || (!story.steps.length && !story.numbers.length)) return null;
  return (
    <section className="story" aria-label="Plain-language summary">
      <div className="news-k">The story behind the numbers</div>
      <div className="story-steps">
        {story.steps.map((st) => (
          <div key={st.k} className="story-step">
            <div className="story-k">{st.k}</div>
            <p className="story-t">{st.t}</p>
          </div>
        ))}
      </div>
      {story.numbers.length > 0 && (
        <div className="story-nums">
          <div className="story-k" style={{ marginBottom: 8 }}>What these numbers mean</div>
          <dl className="story-dl">
            {story.numbers.map((n) => (
              <div key={n.label} className="story-num">
                <dt className="num">{n.label}</dt>
                <dd>{n.plain}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </section>
  );
}

/** The news behind an event: what happened, scraped articles, and live re-scrape button. */
export function NewsCard({ news, compact = false, eventId }: { news: News | null; compact?: boolean; eventId?: string }) {
  const [live, setLive] = useState<NewsRefreshResult | null>(null);
  const refresh = useMutation({
    mutationFn: () => post<NewsRefreshResult>(`/events/${eventId}/news/refresh`),
    onSuccess: (d) => setLive(d),
  });
  if (!news) return <section className="news" aria-label="The news"><div className="news-k">The news</div><p className="muted">No news text or source link was saved with this record.</p></section>;

  const sources = live ? live.items : news.sources;
  const outlets = live ? live.confirmation.outlets : news.outlets;
  const confirmed = live ? live.confirmation.confirmed : news.confirmed;
  const method = live ? live.method : news.method;
  const scrapedAt = live ? live.scraped_at : news.scraped_at;
  const canRefresh = Boolean(eventId && news.scraped_at);

  return (
    <section className="news" aria-label="The news">
      <div className="row spread" style={{ gap: 10 }}>
        <div className="news-k">The news{news.location ? <span> &middot; {news.location}</span> : null}</div>
        <div className="row" style={{ gap: 8 }}>
          {outlets != null && (
            <Chip tone={confirmed ? 'ok' : 'warn'}>
              {confirmed ? `Confirmed · ${outlets} outlets (SOP 2.3)` : `Unconfirmed · ${outlets} outlet`}
            </Chip>
          )}
          {canRefresh && (
            <button type="button" className="btn sm" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
              {refresh.isPending ? 'Scraping live...' : live ? 'Scrape again' : 'Verify live news now'}
            </button>
          )}
        </div>
      </div>
      {(method || scrapedAt) && (
        <div className="mono faint" style={{ fontSize: 12 }}>
          {live ? 'Live re-scrape' : 'Scraped'}{method ? ` via ${method}` : ''}{scrapedAt ? ` · ${formatRelative(scrapedAt)}` : ''}
          {live && ` · ${live.items.length} matching article(s) found`}
        </div>
      )}
      {refresh.isError && (
        <p className="errtext" role="alert">
          {refresh.error instanceof ApiError ? refresh.error.message : 'Could not scrape live news right now.'}
        </p>
      )}
      {news.summary && !sources.some((s) => s.title) && <p className={compact ? 'news-t compact' : 'news-t'}>{news.summary}</p>}
      {sources.length > 0 ? (
        <ul className="news-links">
          {sources.map((s) => (
            <li key={s.url}>
              {s.title ? (
                <a href={s.url} target="_blank" rel="noopener noreferrer" className="news-article">
                  <div className="row spread" style={{ width: '100%', gap: 8 }}>
                    <span className="mono" style={{ fontSize: 12 }}>
                      {s.outlet ?? s.domain}{s.age_days != null ? ` · ${Math.round(s.age_days)}d ago` : s.date ? ` · ${formatDate(s.date)}` : ''}
                    </span>
                    <span style={{ fontSize: 12 }}>Read article <span aria-hidden="true">&#8599;</span><span className="sr"> (opens in a new tab)</span></span>
                  </div>
                  <div className="news-title">{s.title}</div>
                  {s.excerpt && <p className="news-excerpt">{s.excerpt}</p>}
                </a>
              ) : (
                <a href={s.url} target="_blank" rel="noopener noreferrer">
                  <span className="mono">{s.domain}</span><span>Read the full story <span aria-hidden="true">&#8599;</span><span className="sr"> (opens in a new tab)</span></span>
                </a>
              )}
            </li>
          ))}
        </ul>
      ) : <p className="hint">No source link was saved.</p>}
    </section>
  );
}
