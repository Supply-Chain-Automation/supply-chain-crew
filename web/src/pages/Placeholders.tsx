import { Chip, EmptyState, PageHead } from '../components/ui';

export function BuyerPage() {
  return (
    <div className="page">
      <PageHead eyebrow="Buyer workspace" title="Your RFQs and supplier replies" lede="Once an approver releases RFQs, they land here for you to follow up." />
      <EmptyState title="Coming in Phase 2"><Chip tone="gold">Phase 2</Chip>{' '}Released RFQs, supplier acknowledgements and price replies will be tracked here. Until then, released RFQs reach you by email.</EmptyState>
    </div>
  );
}
export function NoticesPage() {
  return (
    <div className="page">
      <PageHead eyebrow="Notices" title="Planning notices" lede="Plain heads-up messages for production planners when supply changes." />
      <EmptyState title="Coming in Phase 2"><Chip tone="gold">Phase 2</Chip>{' '}Notices about delayed parts and revised dates will appear here. Use Overview and Disruptions for the current picture.</EmptyState>
    </div>
  );
}
