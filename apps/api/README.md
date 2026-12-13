# TITAN API

FastAPI backend for TITAN AI.

```bash
cp .env.example .env
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

Interactive docs are at http://localhost:8000/docs.

## Tests

Tests need a local PostgreSQL (16+). They create a throwaway `titan_api_test`
database, apply a small Supabase shim plus every migration in `supabase/migrations`,
and exercise row-level security for real.

```bash
TEST_ADMIN_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres uv run pytest
uv run ruff check . && uv run mypy app
```
