import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { get } from '../api/client';
import { useAuth } from '../api/auth';
import type { ApprovalItem } from '../api/types';
import { EventRow } from '../components/EventRow';
import { Chip, EmptyState, PageHead, Q, Tabs } from '../components/ui';
import { shortLevel } from '../lib/status';

export function ApprovalsPage() {
  const { me } = useAuth();
  const canDecideRole = !!me?.approver_level;
  const [tab, setTab] = useState<'mine' | 'all'>(canDecideRole ? 'mine' : 'all');
  const q = useQuery({ queryKey: ['approvals', tab], queryFn: () => get<{ items: ApprovalItem[] }>(`/approvals?mine=${tab === 'mine' ? 1 : 0}`), refetchInterval: 20000 });
  return (
    <div className="page">
      <PageHead eyebrow="Approvals" title="Decisions waiting" lede="Nothing is released until a person approves. After the CFO window with no decision, the record is held and nothing is sent." />
      <Tabs tabs={[...(canDecideRole ? [{ id: 'mine' as const, label: 'Waiting on me' }] : []), { id: 'all' as const, label: 'All open' }]} value={tab} onChange={setTab} />
      <Q q={q} isEmpty={(d) => d.items.length === 0} empty={
        <EmptyState title={tab === 'mine' ? 'Nothing is waiting on you' : 'No approvals are open'} action={<Link className="btn" to="/overview">Go to Overview</Link>}>
          {tab === 'mine' ? 'When a record needs your level, it will show here and in your email.' : 'Every record has been decided, or none needs a decision right now.'}
        </EmptyState>}>
        {(d) => (
          <div className="list">
            {d.items.map((i) => (
              <div key={i.event_id}>
                <EventRow e={i} approval={i.approval} to={`/approvals/${i.event_id}`} />
                {!i.approval.can_decide && <div style={{ padding: '0 20px 16px', marginTop: -6 }}><Chip tone="warn">Needs {shortLevel(i.approval.required_level)}</Chip></div>}
              </div>
            ))}
          </div>
        )}
      </Q>
    </div>
  );
}
