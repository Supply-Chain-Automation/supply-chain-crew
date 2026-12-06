import type { ApproverLevel, EventStatus, Family, Role, Severity } from '../api/types';
import { formatCountdown, formatTime } from './format';

export function shortLevel(l: ApproverLevel | string | null | undefined): string {
  switch (l) {
    case 'Operations Manager - Procurement': return 'Ops Manager';
    case 'Head of Supply Chain Management': return 'Head of SCM';
    case 'Chief Financial Officer': return 'CFO';
    default: return l ?? '';
  }
}
export const LEVEL_RANK: Record<string, number> = {
  'Operations Manager - Procurement': 1, 'Head of Supply Chain Management': 2, 'Chief Financial Officer': 3,
};
export function canDecideAt(mine: ApproverLevel | null, required: ApproverLevel | null): boolean {
  if (!mine || !required) return false;
  return LEVEL_RANK[mine] >= LEVEL_RANK[required];
}

export interface StatusCtx { level?: string | null; seconds?: number | null; name?: string | null; at?: string | null; reason?: string | null }
export type Tone = 'warn' | 'ok' | 'danger' | 'neutral' | 'info';

/** Exact status vocabulary shown to users. */
export function statusLabel(status: EventStatus, ctx: StatusCtx = {}): string {
  const cd = ctx.seconds != null ? ` - ${formatCountdown(ctx.seconds)}` : '';
  const lvl = shortLevel(ctx.level) || 'approver';
  switch (status) {
    case 'WAITING_APPROVAL': return `Waiting on ${lvl}${cd}`;
    case 'ESCALATED': return `Escalated to ${lvl}${cd}`;
    case 'HELD': return 'Held: no decision after CFO window. Nothing released.';
    case 'APPROVED_RELEASED': return `Approved by ${ctx.name ?? 'approver'}, ${ctx.at ? formatTime(ctx.at) : ''} - RFQs released`.replace(', -', ' -');
    case 'APPROVED_RELEASE_PENDING': return 'Approved - release pending';
    case 'REJECTED': return `Rejected by ${ctx.name ?? 'approver'}: ${ctx.reason ?? 'no reason recorded'}`;
    case 'QUEUED': return 'Waiting to deliver';
    case 'DEAD': return 'Delivery failed after 6 attempts';
    case 'NO_ACTION': return 'Material event, no action needed';
    case 'BACKUP_WEAKENED': return 'Backup weakened, no RFQ needed';
    case 'UNCONFIRMED': return 'Unconfirmed - 1 source - re-check in 24 h';
    case 'ANALYST_REVIEW': return 'Needs analyst review';
    case 'RECORDING': return 'Recording';
    case 'REJECTED_BY_WORKFLOW': return 'Rejected by workflow checks';
  }
}

export function statusTone(status: EventStatus): Tone {
  switch (status) {
    case 'WAITING_APPROVAL': case 'ESCALATED': case 'ANALYST_REVIEW': case 'QUEUED': case 'APPROVED_RELEASE_PENDING': return 'warn';
    case 'HELD': case 'DEAD': case 'REJECTED': case 'REJECTED_BY_WORKFLOW': return 'danger';
    case 'APPROVED_RELEASED': return 'ok';
    default: return 'neutral';
  }
}

export const FAMILY_LABEL: Record<Family, string> = {
  PORT_SHIPPING: 'Ports and shipping', WEATHER_DISASTER: 'Weather and disaster', TRADE_GEOPOLITICS: 'Trade and geopolitics',
  LABOUR: 'Labour', SUPPLIER_SPECIFIC: 'Supplier incident', MATERIALS_PRICE: 'Materials and price',
  INFRASTRUCTURE: 'Infrastructure', HEALTH_SAFETY: 'Health and safety',
};
export const FAMILIES = Object.keys(FAMILY_LABEL) as Family[];
export const familyLabel = (f: Family | null | undefined) => (f ? FAMILY_LABEL[f] : 'Unclassified');

export const SEVERITY_LABEL: Record<Severity, string> = { L1: 'L1 Watch', L2: 'L2 Action', L3: 'L3 Critical' };

export const ROLE_LABEL: Record<Role, string> = {
  analyst: 'Supply analyst', ops_manager: 'Operations Manager', head_scm: 'Head of SCM', cfo: 'CFO',
  buyer: 'Buyer', planner: 'Planner', admin: 'Administrator', auditor: 'Auditor',
};

/** Where a role lands after login. `hasApprovals` = the approvals inbox has items for this user. */
export function landingPath(role: Role, hasApprovals: boolean): string {
  switch (role) {
    case 'ops_manager': case 'head_scm': case 'cfo': return hasApprovals ? '/approvals' : '/overview';
    case 'buyer': return '/buyer';
    case 'planner': return '/notices';
    case 'admin': return '/admin';
    case 'auditor': return '/audit';
    default: return '/overview';
  }
}

export interface NavItem { to: string; label: string }
const ALL: Record<string, NavItem> = {
  overview: { to: '/overview', label: 'Overview' }, disruptions: { to: '/disruptions', label: 'Disruptions' },
  approvals: { to: '/approvals', label: 'Approvals' }, runs: { to: '/runs', label: 'Run Center' },
  inventory: { to: '/inventory', label: 'Inventory risk' }, suppliers: { to: '/suppliers', label: 'Suppliers' },
  policy: { to: '/policy', label: 'Policy library' }, audit: { to: '/audit', label: 'Audit' },
  admin: { to: '/admin', label: 'Admin' }, signals: { to: '/signals', label: 'Signals' },
  buyer: { to: '/buyer', label: 'Buyer workspace' }, notices: { to: '/notices', label: 'Notices' },
};
const NAV_BY_ROLE: Record<Role, string[]> = {
  analyst: ['overview', 'disruptions', 'approvals', 'runs', 'inventory', 'suppliers', 'policy', 'audit', 'signals'],
  ops_manager: ['approvals', 'overview', 'disruptions', 'inventory', 'suppliers', 'policy'],
  head_scm: ['approvals', 'overview', 'disruptions', 'inventory', 'suppliers', 'policy', 'audit'],
  cfo: ['approvals', 'overview', 'disruptions', 'inventory', 'suppliers', 'policy', 'audit'],
  buyer: ['buyer', 'disruptions', 'suppliers', 'inventory', 'policy'],
  planner: ['notices', 'overview', 'disruptions', 'inventory'],
  admin: ['admin', 'overview', 'disruptions', 'approvals', 'runs', 'inventory', 'suppliers', 'policy', 'audit', 'signals'],
  auditor: ['audit', 'disruptions', 'policy'],
};
export const navFor = (role: Role): NavItem[] => NAV_BY_ROLE[role].map((k) => ALL[k]);
export function canVisit(role: Role, path: string): boolean {
  if (path === '/' || path === '') return true;   // the landing route redirects each role to its own start screen
  if (path.startsWith('/signals')) return NAV_BY_ROLE[role].includes('signals') || role === 'analyst';
  const seg = '/' + path.split('/')[1];
  return navFor(role).some((n) => n.to === seg);
}
