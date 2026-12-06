import { useQuery } from '@tanstack/react-query';
import { get } from '../api/client';
import type { Inventory, SupplierRow } from '../api/types';
import { Chip, EmptyState, PageHead, Q } from '../components/ui';

export function SuppliersPage() {
  const q = useQuery({ queryKey: ['suppliers'], queryFn: () => get<{ items: SupplierRow[] }>('/suppliers') });
  const inv = useQuery({ queryKey: ['inventory'], queryFn: () => get<Inventory>('/inventory') });
  return (
    <div className="page">
      <PageHead eyebrow="Suppliers" title="Approved vendor list" lede="Who supplies what, and how many eligible backups stand behind each part." />
      <Q q={q} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No suppliers listed">The approved vendor list is empty.</EmptyState>}>
        {(d) => (
          <div className="tablewrap"><table>
            <thead><tr><th>Supplier</th><th>Country</th><th>AVL status</th><th>Role</th><th>Eligible backups per part</th></tr></thead>
            <tbody>{d.items.map((s) => (
              <tr key={s.supplier_id}>
                <td><span className="mono">{s.supplier_id}</span><div>{s.supplier_name}</div></td><td>{s.country}</td>
                <td><Chip tone={s.avl_status === 'Approved' ? 'ok' : 'warn'}>{s.avl_status}</Chip></td><td className="muted">{s.role_summary}</td>
                <td>{inv.isPending ? <span className="faint">Loading...</span> : inv.isError ? <span className="faint">Not available</span> : (
                  <div className="chips">{s.parts.map((pid) => {
                    const n = inv.data.parts.find((p) => p.part_id === pid)?.eligible_backups;
                    return <Chip key={pid} tone={n === 0 ? 'danger' : n == null ? 'neutral' : 'ok'}><span className="mono">{pid}</span>: {n == null ? 'unknown' : n === 0 ? 'none left' : n}</Chip>;
                  })}</div>)}</td>
              </tr>))}</tbody>
          </table></div>
        )}
      </Q>
    </div>
  );
}
