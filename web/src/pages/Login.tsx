import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../api/auth';
import { ApiError, backend } from '../api/client';

const DEV_PASSWORD = 'demo';
const DEV: { role: string; title: string; lands: string }[] = [
  { role: 'analyst', title: 'SCM Analyst', lands: 'Overview and Run Center' },
  { role: 'ops_manager', title: 'Operations Manager', lands: 'Approvals, up to ₹25 lakh' },
  { role: 'head_scm', title: 'Head of SCM', lands: 'Approvals, up to ₹1 crore' },
  { role: 'cfo', title: 'Chief Financial Officer', lands: 'Approvals, any amount' },
  { role: 'buyer', title: 'Buyer', lands: 'Buyer workspace' },
  { role: 'planner', title: 'Production Planner', lands: 'Notices' },
  { role: 'admin', title: 'Platform Admin', lands: 'Health and email routes' },
  { role: 'auditor', title: 'Auditor', lands: 'Audit timeline' },
];

export function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState(''); const [pw, setPw] = useState('');
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const signIn = async (em: string, password: string) => {
    setBusy(true); setErr(null);
    try { await login(em, password); nav('/', { replace: true }); }
    catch (x) { setErr(x instanceof ApiError ? x.message : 'Could not sign in. Try again.'); }
    finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void signIn(email, pw); };
  return (
    <div className="login">
      <div className="box">
        <div className="eyebrow">Aravalli Mobility &middot; Manesar</div>
        <h1>Disruption Desk</h1>
        <p className="lede">Sign in to review supply disruptions and approve or reject the buys they trigger.</p>
        <form onSubmit={submit} style={{ marginTop: 32 }} aria-describedby={err ? 'login-err' : undefined}>
          <div className="field"><label htmlFor="em">Email</label><input id="em" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
          <div className="field"><label htmlFor="pw">Password</label><input id="pw" type="password" autoComplete="current-password" required value={pw} onChange={(e) => setPw(e.target.value)} /></div>
          {err && <p className="errtext" id="login-err" role="alert" style={{ marginBottom: 12 }}>{err}</p>}
          <button className="btn primary block" disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button>
        </form>
        <div className="devs">
          <h2>Demo accounts</h2>
          <p className="hint" style={{ marginBottom: 12 }}>Select an account to sign in. Local development only; the password for every account is <span className="mono">{DEV_PASSWORD}</span>. {backend.mock && 'Running on demo data, no server connected.'}</p>
          <div className="demo-list">
            {DEV.map((d) => {
              const em = `${d.role}@aravalli.local`;
              return (
                <button key={d.role} type="button" className="demo-acct" disabled={busy} onClick={() => { setEmail(em); setPw(DEV_PASSWORD); void signIn(em, DEV_PASSWORD); }}>
                  <span className="t">{d.title}</span>
                  <span className="mono e">{em}</span>
                  <span className="l">{d.lands}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
