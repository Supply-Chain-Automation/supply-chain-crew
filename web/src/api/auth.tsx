import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, ApiError, get } from './client';
import type { Me } from './types';

interface AuthCtx { me: Me | null; ready: boolean; login: (email: string, password: string) => Promise<Me>; logout: () => Promise<void> }
const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    get<Me>('/me').then(setMe).catch((e) => { if (!(e instanceof ApiError)) console.warn(e); }).finally(() => setReady(true));
  }, []);
  const login = useCallback(async (email: string, password: string) => {
    const m = await api<Me>('POST', '/auth/login', { email, password }); setMe(m); return m;
  }, []);
  const logout = useCallback(async () => { try { await api('POST', '/auth/logout', {}); } finally { setMe(null); } }, []);
  const v = useMemo(() => ({ me, ready, login, logout }), [me, ready, login, logout]);
  return <Ctx.Provider value={v}>{children}</Ctx.Provider>;
}
export function useAuth(): AuthCtx { const c = useContext(Ctx); if (!c) throw new Error('AuthProvider missing'); return c; }
