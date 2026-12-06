# Disruption Desk (web)

Vite + React 18 + TypeScript, react-router, TanStack Query. Hand-written dark OLED CSS, fonts self-hosted via @fontsource.

```bash
npm install
npm run dev          # proxies /api to http://localhost:8000; falls back to mock data if the API is unreachable
npm run dev:mock     # force mock mode (VITE_MOCK=1), typed fixtures for scenarios A to D
npm run build        # tsc + vite build
npm test             # vitest (formatting, countdown, status labels, role routing)
```

Dev accounts: `<role>@aravalli.local` / `demo` (roles: analyst, ops_manager, head_scm, cfo, buyer, planner, admin, auditor).
Types in `src/api/types.ts` follow `docs/API_CONTRACT.md`. Mock server: `src/mock/`.
Optional screenshots: `node scripts/shots.mjs` (dev server running, Chrome installed, `playwright-core`).
Buyer workspace, Notices and Signals are Phase 2 placeholders.
