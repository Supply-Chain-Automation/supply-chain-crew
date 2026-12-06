import { mockRequest, mockStream } from '../mock/handler';
import type { RunEvent, RunSummary } from './types';

export const backend = { mock: import.meta.env.VITE_MOCK === '1' };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public body?: unknown) { super(message); }
}

/** Decide mock vs real once, before the app renders. */
export async function initBackend(): Promise<void> {
  if (backend.mock) return;
  try {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 1500);
    const res = await fetch('/api/health/live', { signal: ctl.signal });
    clearTimeout(t);
    const j = await res.json().catch(() => null);
    if (!res.ok || !j?.ok) backend.mock = true;
  } catch { backend.mock = true; }
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  let status: number; let data: unknown;
  if (backend.mock) {
    const r = await mockRequest(method, '/api' + path, body);
    status = r.status; data = r.body;
  } else {
    let res: Response;
    try {
      res = await fetch('/api' + path, { method, credentials: 'same-origin', headers: body ? { 'Content-Type': 'application/json' } : undefined, body: body ? JSON.stringify(body) : undefined });
    } catch {
      throw new ApiError(0, 'NETWORK', 'Could not reach the server. Check your connection and try again.');
    }
    status = res.status; data = await res.json().catch(() => null);
  }
  if (status >= 200 && status < 300) return data as T;
  const e = (data as { error?: { code: string; message: string } } | null)?.error;
  throw new ApiError(status, e?.code ?? (data as { outcome?: string } | null)?.outcome ?? 'ERROR', e?.message ?? `Request failed (${status}).`, data);
}
export const get = <T,>(path: string) => api<T>('GET', path);
export const post = <T,>(path: string, body?: unknown) => api<T>('POST', path, body ?? {});

/** Live trace over SSE (or scripted timers in mock mode). Returns a stop function. */
export function streamRun(id: string, onStep: (e: RunEvent) => void, onEnd: (r: RunSummary) => void, onError: () => void): () => void {
  if (backend.mock) return mockStream(id, onStep, onEnd);
  const es = new EventSource(`/api/runs/${id}/stream`);
  es.addEventListener('step', (m) => onStep(JSON.parse((m as MessageEvent).data)));
  es.addEventListener('end', (m) => { onEnd(JSON.parse((m as MessageEvent).data)); es.close(); });
  es.onerror = () => { es.close(); onError(); };
  return () => es.close();
}

export function qsOf(params: Record<string, string | undefined | null>): string {
  const u = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v) u.set(k, v); });
  const s = u.toString();
  return s ? `?${s}` : '';
}
