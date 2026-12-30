# Database setup

Set `DATABASE_URL` to a PostgreSQL connection string. Supabase users should choose a pooled or direct URL appropriate to the runtime and keep credentials in environment variables or Streamlit secrets; do not commit credentials.

Example shape:

```text
postgresql+psycopg://USER:PASSWORD@HOST:5432/postgres
```

Create a new development database only when approved and when an empty database/schema is intended:

```powershell
$env:DATABASE_URL="postgresql+psycopg://..."
python -m alembic upgrade head
```

Apply migrations:

```powershell
python -m alembic upgrade head
```

Downgrade one revision:

```powershell
python -m alembic downgrade -1
```

Downgrade to no revisions:

```powershell
python -m alembic downgrade base
```

These commands affect the configured database. Review migrations and target the intended database before running them; do not use destructive reset commands on an existing database.
