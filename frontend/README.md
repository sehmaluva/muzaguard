# Muzaguard frontend

React, TypeScript, and Vite. This is the coordinator dashboard. It does not decide the flood level and it does not send a warning by itself.

Sign-in uses the backend JWT endpoints. The shell then loads readings, the rate-of-rise decision, alerts, community reports, and the unread-report count. That refresh runs every 15 seconds while a session is open (`usePolling` in `src/hooks/usePolling.ts`, started from `src/App.tsx`). The water-level page and the recipient directory poll on the same 15-second interval. The Indigenous Knowledge badge is `GET /api/iks/reports/unread-count/`. Opening a report marks it read.

Screens:

- Situation, water level, and the current decision (normal, moderate, or high).
- Indigenous Knowledge: classified reports, unclassified text kept for review, photos, and voice notes. A rescue coordinator or admin can file a report. A viewer can read.
- Early warnings: the queue, approval, and delivery results.
- Community and users: admin only. Name, masked phone, ward, village, self-declared role, and registration status. Filters include ward and registration status. Phone edits go to the admin-only phone endpoint. The directory does not show a full number.
- Gateways: coordinator tools for a test send.

`admin`, `rescue_coordinator`, and `viewer` match `core.Profile` on the backend. A community role collected during registration is not one of these accounts.

## Setup

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

The dev server is `http://localhost:5173`. The API base defaults to `http://localhost:8000/api`.

```bash
npm run build      # tsc and the production bundle
npm run preview
```

`VITE_API_BASE_URL` is the only client variable. On Render it is set to `https://muzaguard-backend.onrender.com/api` in `render.yaml`. The backend must list that site in `DJANGO_CORS_ALLOWED_ORIGINS`.

Source that matters: `src/pages/` for each screen, `src/services/api.ts` for the client, `src/components/` for shared widgets. Charts live under `src/components/charts/`.
