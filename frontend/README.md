# Muzaguard Frontend

React + TypeScript + Vite dashboard for Muzaguard.

The dashboard is the reviewer and focal-person console. It signs in to the
API, shows sensor readings with the model and baselines, and records IKS
reports.

## Stack

- React
- TypeScript
- Vite

## Source layout

```text
frontend/src/
├── components/   # reusable UI components
├── pages/        # route-level views
├── services/     # API clients / data fetching
├── hooks/        # custom React hooks
├── types/        # shared TypeScript types
├── charts/       # data-visualization components
├── layouts/      # page/layout shells
├── lib/          # utilities & helpers
├── App.tsx
└── main.tsx
```

## Setup

```bash
cd frontend
npm install
cp .env.example .env      # set VITE_API_BASE_URL
```

## Scripts

```bash
npm run dev        # start the Vite dev server (default: http://localhost:5173)
npm run build      # type-check + production build
npm run preview    # preview the production build
```

## Environment

- `VITE_API_BASE_URL`- base URL of the backend API (default
  `http://localhost:8000/api`). Only `VITE_`-prefixed variables are exposed to
  client code.
