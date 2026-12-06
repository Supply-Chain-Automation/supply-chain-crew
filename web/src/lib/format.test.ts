import { describe, expect, it } from 'vitest';
import { formatCountdown, formatDate, formatInr, formatInrCompact, formatTime, groupIndian } from './format';
import { canDecideAt, canVisit, landingPath, navFor, statusLabel } from './status';

describe('indian formatting', () => {
  it('groups lakh and crore', () => {
    expect(groupIndian(50299000)).toBe('5,02,99,000');
    expect(groupIndian(999)).toBe('999');
    expect(groupIndian(1000)).toBe('1,000');
    expect(groupIndian(123456)).toBe('1,23,456');
    expect(groupIndian(-1500000)).toBe('-15,00,000');
  });
  it('prefixes the rupee sign', () => {
    expect(formatInr(50299000)).toBe('\u20B95,02,99,000');
    expect(formatInr(null)).toBe('\u2014');
  });
  it('compacts to lakh and crore', () => {
    expect(formatInrCompact(50299000)).toBe('\u20B95.03 crore');
    expect(formatInrCompact(1250000)).toBe('\u20B912.5 lakh');
    expect(formatInrCompact(45000)).toBe('\u20B945,000');
  });
});

describe('IST dates', () => {
  it('converts UTC to IST', () => {
    expect(formatDate('2026-12-05T20:00:00Z')).toBe('06 Dec 2026');
    expect(formatTime('2026-12-05T08:30:00Z')).toBe('14:00 IST');
    expect(formatDate('2026-09-05T08:30:00Z')).toBe('05 Sep 2026');
  });
});

describe('countdown', () => {
  it('formats durations', () => {
    expect(formatCountdown(5 * 3600 + 12 * 60)).toBe('5 h 12 m');
    expect(formatCountdown(42 * 60)).toBe('42 m');
    expect(formatCountdown(26 * 3600)).toBe('1 d 2 h');
    expect(formatCountdown(0)).toBe('Due now');
    expect(formatCountdown(30)).toBe('under 1 m');
  });
});

describe('status labels', () => {
  it('uses the exact vocabulary', () => {
    expect(statusLabel('WAITING_APPROVAL', { level: 'Chief Financial Officer', seconds: 3600 })).toBe('Waiting on CFO - 1 h 0 m');
    expect(statusLabel('ESCALATED', { level: 'Head of Supply Chain Management', seconds: 600 })).toBe('Escalated to Head of SCM - 10 m');
    expect(statusLabel('HELD')).toBe('Held: no decision after CFO window. Nothing released.');
    expect(statusLabel('NO_ACTION')).toBe('Material event, no action needed');
    expect(statusLabel('BACKUP_WEAKENED')).toBe('Backup weakened, no RFQ needed');
    expect(statusLabel('UNCONFIRMED')).toBe('Unconfirmed - 1 source - re-check in 24 h');
    expect(statusLabel('REJECTED', { name: 'A. Rao', reason: 'Price too high' })).toBe('Rejected by A. Rao: Price too high');
    expect(statusLabel('DEAD')).toBe('Delivery failed after 6 attempts');
    expect(statusLabel('QUEUED')).toBe('Waiting to deliver');
    expect(statusLabel('ANALYST_REVIEW')).toBe('Needs analyst review');
    expect(statusLabel('APPROVED_RELEASE_PENDING')).toBe('Approved - release pending');
    expect(statusLabel('APPROVED_RELEASED', { name: 'N. Iyer', at: '2026-12-05T08:30:00Z' })).toBe('Approved by N. Iyer, 14:00 IST - RFQs released');
  });
});

describe('roles', () => {
  it('ranks approver levels', () => {
    expect(canDecideAt('Chief Financial Officer', 'Head of Supply Chain Management')).toBe(true);
    expect(canDecideAt('Operations Manager - Procurement', 'Chief Financial Officer')).toBe(false);
    expect(canDecideAt(null, 'Chief Financial Officer')).toBe(false);
  });
  it('lets every role open the landing route, so sign-in cannot redirect in a loop', () => {
    for (const r of ['analyst', 'ops_manager', 'head_scm', 'cfo', 'buyer', 'planner', 'admin', 'auditor'] as const) {
      expect(canVisit(r, '/')).toBe(true);
      expect(canVisit(r, landingPath(r, true))).toBe(true);
      expect(canVisit(r, landingPath(r, false))).toBe(true);
    }
  });
  it('routes landing by role', () => {
    expect(landingPath('analyst', false)).toBe('/overview');
    expect(landingPath('cfo', true)).toBe('/approvals');
    expect(landingPath('cfo', false)).toBe('/overview');
    expect(landingPath('buyer', false)).toBe('/buyer');
    expect(landingPath('auditor', false)).toBe('/audit');
    expect(landingPath('admin', false)).toBe('/admin');
  });
  it('hides nav a role cannot use', () => {
    expect(navFor('buyer').some((n) => n.to === '/runs')).toBe(false);
    expect(navFor('analyst').some((n) => n.to === '/runs')).toBe(true);
  });
});
