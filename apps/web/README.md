# TITAN Web

Next.js (App Router) frontend for TITAN AI.

```bash
cp .env.example .env.local   # fill in your Supabase URL and publishable key
pnpm install
pnpm dev
```

The app expects the API (`apps/api`) on `TITAN_API_URL`. Sign-in uses Supabase Auth;
every data call goes to the API with the user's access token.

Scripts: `pnpm lint`, `pnpm typecheck`, `pnpm build`.

Note: this project uses Next.js 16. Middleware is now `src/proxy.ts`. See `AGENTS.md`.
