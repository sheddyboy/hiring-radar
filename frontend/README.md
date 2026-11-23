# Hiring Radar frontend

Next.js app for consultants. It talks only to the FastAPI backend; Supabase is used for Microsoft sign-in only.

## Setup

1. `cp .env.example .env.local` and fill in the API URL, Supabase URL and Supabase publishable key.
2. In Supabase, add `http://localhost:3000/auth/callback` to Authentication > URL Configuration > Redirect URLs.
3. `pnpm install`
4. Start the API (`uv run fastapi dev app/main.py` in `backend/`), then `pnpm dev` and open http://localhost:3000.
5. Discovery and refresh runs from the Runs tab need the worker: `uv run python -m app.worker` in `backend/`.

For local testing before Microsoft is set up, set `NEXT_PUBLIC_DEV_PASSWORD_LOGIN=true` in `.env.local` to also show an email and password form for Supabase email users. Never set it in production.

A user needs a profile before the app lets them in: sign in once, then an admin runs the seed `add-user` command in `backend/`.

## Commands

- `pnpm dev`: dev server on :3000
- `pnpm lint`, `pnpm typecheck`, `pnpm build`
- `pnpm test`: unit tests for plain functions (Vitest); no network
- `pnpm gen:api`: regenerate `src/lib/api-types.ts` from the running API's OpenAPI schema (set `API_URL` if it is not on :8000)
