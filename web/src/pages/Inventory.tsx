import { useQuery } from '@tanstack/react-query';
import { get } from '../api/client';
import type { Inventory } from '../api/types';
import { Chip, EmptyState, PageHead, Q, Why } from '../components/ui';
import { formatInr, formatNum } from '../lib/format';

export function InventoryPage() {
  const q = useQuery({ queryKey: ['inventory'], queryFn: () => get<Inventory>('/inventory') });
  return (
    <div className="page">
      <PageHead eyebrow="Inventory risk" title="Cover against delay" lede="Days of cover for every part, sorted lowest first. A part triggers a buy when cover is below the expected delay plus 5 days." />
      <Q q={q} isEmpty={(d) => d.parts.length === 0} empty={<EmptyState title="No parts in the ERP view">Nothing was returned from the inventory source. Check the Admin health page.</EmptyState>}>
        {(d) => (
          <>
            <div className="tablewrap"><table>
              <thead><tr><th>Part</th><th className="r">Cover</th><th className="r">Daily use</th><th className="r">Backups</th><th>Matched by</th><th>State</th></tr></thead>
              <tbody>{[...d.parts].sort((a, b) => a.days_of_cover - b.days_of_cover).map((p) => (
                <tr key={p.part_id}>
                  <td><span className="mono">{p.part_id}</span><div className="muted" style={{ fontSize: 13 }}>{p.part_name}</div></td>
                  <td className="r num"><b style={{ fontFamily: 'var(--f-display)', fontSize: 20, fontWeight: 400 }}>{p.days_of_cover} d</b></td>
                  <td className="r num">{formatNum(p.daily_consumption)}</td><td className="r num">{p.eligible_backups}</td>
                  <td>{p.matched_by}{p.erp_matched && <span className="tick"> &#10003;</span>}</td>
                  <td><Chip tone={p.action === 'RFQ' ? 'warn' : p.action === 'REVIEW' ? 'danger' : 'neutral'}>{p.action === 'RFQ' ? 'Below trigger' : p.action === 'WATCH' ? 'Watch' : p.action === 'REVIEW' ? 'Needs review' : 'Covered'}</Chip>
                    <div style={{ marginTop: 8, maxWidth: 360 }}><Why label="Formula" formula={p.formula || 'No active disruption touches this part.'} clauses={p.clauses} matchedBy={p.matched_by} erp={p.erp_matched} /></div></td>
                </tr>))}</tbody>
            </table></div>
            <section className="section"><h2>Open orders by port</h2>
              {d.lanes.length === 0 ? <EmptyState title="No open orders on any lane">No purchase orders are currently in transit.</EmptyState> : (
                <div className="tablewrap"><table><thead><tr><th>Port</th><th>Country</th><th className="r">Parts</th><th className="r">Open PO value</th></tr></thead>
                  <tbody>{d.lanes.map((l) => <tr key={l.port}><td>{l.port}</td><td>{l.country}</td><td className="r num">{l.parts}</td><td className="r num">{formatInr(l.open_po_value_inr)}</td></tr>)}</tbody></table></div>)}
            </section>
          </>
        )}
      </Q>
    </div>
  );
}
