import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { get, qsOf } from '../api/client';
import type { PolicyClause } from '../api/types';
import { EmptyState, PageHead, Q } from '../components/ui';

export function PolicyPage() {
  const [text, setText] = useState('');
  const q = useQuery({ queryKey: ['clauses', text], queryFn: () => get<{ items: PolicyClause[] }>(`/policy/clauses${qsOf({ q: text.trim() })}`), placeholderData: (p) => p });
  return (
    <div className="page">
      <PageHead eyebrow="Policy library" title="The rules behind every decision" lede="Search the SOP and contract clauses the crew cites. Every figure on a record points back to one of these." />
      <div className="field" style={{ maxWidth: 520 }}><label htmlFor="pq">Search clauses</label><input id="pq" type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Try: approval, capacity, trigger" /></div>
      <Q q={q} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title={text ? `No clause matches "${text}"` : 'No clauses loaded'}>{text ? 'Try a shorter or different word.' : 'The knowledge base returned nothing. Check the Admin health page.'}</EmptyState>}>
        {(d) => (
          <div className="list">{d.items.map((c) => (
            <article className="item" key={c.doc + c.clause}>
              <div className="row spread"><div className="title">{c.section}</div><span className="chip">{c.kind}</span></div>
              <div className="mono faint">{c.doc} &middot; {c.clause} &middot; page {c.page}</div>
              <p style={{ maxWidth: '75ch' }}>{c.text}</p>
            </article>))}</div>
        )}
      </Q>
    </div>
  );
}
