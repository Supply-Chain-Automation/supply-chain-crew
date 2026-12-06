import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, ApiError, get } from '../api/client';
import { Chip, EmptyState, PageHead } from '../components/ui';

const PHASE2 = 'Signals and manual reports arrive in Phase 2. Nothing you type here is saved yet.';

export function SignalsPage() {
  const q = useQuery({ queryKey: ['signals'], queryFn: () => get<unknown>('/signals'), retry: false });
  const notReady = q.isError && q.error instanceof ApiError && q.error.status === 501;
  return (
    <div className="page">
      <PageHead eyebrow="Signals" title="Tips from the field" lede="Reports from buyers, plant staff and suppliers will land here for the analyst to confirm." right={<Link className="btn primary" to="/signals/report">Report a disruption</Link>} />
      {q.isPending ? <EmptyState title="Checking">Looking for signals.</EmptyState> : notReady ? (
        <EmptyState title="Coming in Phase 2"><Chip tone="gold">Phase 2</Chip>{' '}{PHASE2}</EmptyState>
      ) : q.isError ? <EmptyState title="This could not be loaded">Try again in a moment.</EmptyState> : <EmptyState title="No signals yet">When someone reports a disruption it will appear here.</EmptyState>}
    </div>
  );
}

export function ReportPage() {
  const [sent, setSent] = useState<'idle' | 'phase2' | 'error'>('idle');
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault(); setBusy(true);
    const f = new FormData(e.currentTarget);
    try { await api('POST', '/signals', { what: f.get('what'), where: f.get('where'), source: f.get('source') }); setSent('idle'); }
    catch (x) { setSent(x instanceof ApiError && x.status === 501 ? 'phase2' : 'error'); }
    finally { setBusy(false); }
  };
  return (
    <div className="page">
      <Link to="/signals" className="muted" style={{ fontSize: 13 }}>&larr; Signals</Link>
      <PageHead eyebrow="Report a disruption" title="Tell the desk what you heard" lede="Describe anything that could hold up supply. An analyst will check it against the ERP." />
      <form className="card" onSubmit={submit} style={{ maxWidth: 640 }}>
        <div className="field"><label htmlFor="what">What happened</label><textarea id="what" name="what" required /></div>
        <div className="field"><label htmlFor="where">Where (port, supplier or part)</label><input id="where" name="where" type="text" /></div>
        <div className="field"><label htmlFor="src">How do you know</label><input id="src" name="source" type="text" placeholder="Link, name or call" /></div>
        <button className="btn primary" disabled={busy}>{busy ? 'Sending...' : 'Send report'}</button>
        {sent === 'phase2' && <p role="status" className="status-line" style={{ marginTop: 16 }}><Chip tone="gold">Phase 2</Chip> Coming in Phase 2. Your report was not saved. For now, tell the supply analyst directly.</p>}
        {sent === 'error' && <p role="alert" className="errtext" style={{ marginTop: 16 }}>Could not send. Try again.</p>}
      </form>
    </div>
  );
}
