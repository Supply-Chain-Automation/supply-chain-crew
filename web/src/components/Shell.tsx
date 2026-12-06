import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { backend, get } from '../api/client';
import { useAuth } from '../api/auth';
import type { ApprovalItem } from '../api/types';
import { navFor, ROLE_LABEL } from '../lib/status';

export function Shell() {
  const { me, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);
  const approver = me && ['ops_manager', 'head_scm', 'cfo'].includes(me.role);
  const mine = useQuery({ queryKey: ['approvals', 'mine'], queryFn: () => get<{ items: ApprovalItem[] }>('/approvals?mine=1'), enabled: !!approver, refetchInterval: 30000 });
  if (!me) return null;
  const count = mine.data?.items.length ?? 0;
  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <header className="topbar">
        <b>Disruption Desk</b>
        <button className="btn sm" aria-expanded={open} aria-controls="sidenav" onClick={() => setOpen(!open)}>{open ? 'Close' : 'Menu'}</button>
      </header>
      {open && <div className="scrim" onClick={() => setOpen(false)} />}
      <aside className={`side ${open ? 'open' : ''}`} id="sidenav">
        <div className="brand"><b>Disruption Desk</b><span>Aravalli Mobility</span></div>
        <nav className="nav" aria-label="Main">
          {navFor(me.role).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === '/overview'} className={({ isActive }) => (isActive ? 'active' : '')}>
              {n.label}{n.to === '/approvals' && count > 0 && <span className="dot" aria-label={`${count} waiting on you`}>{count}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="who">
          <div className="name">{me.name}</div><div className="role">{ROLE_LABEL[me.role]}</div>
          <button className="btn sm" onClick={() => logout()}>Sign out</button>
        </div>
      </aside>
      <main className="main" id="main" tabIndex={-1}><Outlet /></main>
      {backend.mock && <div className="demo-tag">Demo data</div>}
    </div>
  );
}
