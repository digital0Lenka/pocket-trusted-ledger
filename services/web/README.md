# services/web

React 18 + Vite + TypeScript + Tailwind + Recharts UI, served by nginx (non-root, port 3000) which proxies `/api/` and `/webhooks/` to `api:8000`
(SSE on `/api/events/stream` with `proxy_buffering off`). API contract: [`docs/API.md`](../../docs/API.md).

```
npm install
npm run dev      # http://localhost:3000, proxies /api to http://localhost:8000
npm run build    # vite build only (no tsc gate)
```

`src/api.ts` is the typed client, `src/state.tsx` holds the shared state (features, users, Data Trust polling, the single SSE hub), `src/pages/*` are the screens.
