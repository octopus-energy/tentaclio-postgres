
# tentaclio-postgres

A package containing all the dependencies for the postgresql tentaclio schema .

## Quick Start

This project comes with a `Makefile` which is ready to do basic common tasks

```
$ make help
install                       Initalise the virtual env installing deps
clean                         Remove all the unwanted clutter
lock                          Lock dependencies
update                        Update dependencies (whole tree)
sync                          Install dependencies as per the lock file
lint                          Lint files with flake and mypy
format                        Run black and isort
test                          Run unit tests
circleci                      Validate circleci configuration (needs circleci cli)
```

## Migrating from `tentaclio-postgres<1.0.0` to `tentaclio-postgres>=1.0.0` (psycopg 2 to psycopg 3)

`tentaclio-postgres>=1.0.0` requires SQLAlchemy 2.1 or later and uses psycopg 3 instead of
psycopg2. The driver now sends SQL and parameter values to PostgreSQL separately by default. Review
existing `tentaclio-postgres<1.0.0` SQL queries that rely on values being substituted into the SQL
before PostgreSQL parses it.

See [Differences from psycopg2](https://www.psycopg.org/psycopg3/docs/basic/from_pg2.html)
and this [article](https://note.com/tane_log/n/n181dbb8359b2?hl=en) for more information.

### Passing parameters

Pass parameters using the following syntax depending on the client method you are using:

| Client method | Placeholder | Keyword argument |
| --- | --- | --- |
| `query()` and `execute()` | `:name` (SQLAlchemy) | `parameters={"name": value}` |
| `get_df()` with a SQL string | `%(name)s` (psycopg) | `params={"name": value}` |
| `get_pl()` | `:name` (SQLAlchemy) | `execute_options={"parameters": {"name": value}}` |
| `get_df_unsafe()` | Not supported | `params` must be `None` |

### Passing tuple to IN

psycopg2 supported passing a tuple to IN like `WHERE id IN :ids`, but in psycopg 3 you must use
`WHERE id = ANY(:ids)` and pass a **list** instead of a tuple. With `tentaclio-postgres>=1.0.0`
write:

```python
ids = [1, 2, 3]
rows = client.query(
    "SELECT * FROM customers WHERE id = ANY(:ids)",
    parameters={"ids": ids},
).all()

df = client.get_df(
    "SELECT * FROM customers WHERE id = ANY(%(ids)s)",
    params={"ids": ids},
)

pl_df = client.get_pl(
    "SELECT * FROM customers WHERE id = ANY(:ids)",
    execute_options={"parameters": {"ids": ids}},
)
```

### Other SQL patterns to check

Make the following adjustments when using bound parameters in these scenarios. Match the casts to
the actual column or parameter type.

| `tentaclio-postgres<1.0.0` | `tentaclio-postgres>=1.0.0` |
| --- | --- |
| `SET statement_timeout = :ms` | `SELECT set_config('statement_timeout', :ms, false)` with a string such as `"5000"` |
| `NOTIFY jobs, :payload` | `SELECT pg_notify('jobs', :payload)` |
| `now() - interval :span` | `now() - CAST(:span AS interval)` |
| `:x IS NULL` when `x` can be `None` | `CAST(:x AS text) IS NULL` |
| `:id IS NULL OR id = :id` | `CAST(:id AS integer) IS NULL OR id = :id` |
| `json_build_array(:a, :b)` for strings | `json_build_array(CAST(:a AS text), CAST(:b AS text))` |

For `SET LOCAL`, pass `true` instead of `false` to `set_config()` within the transaction
that needs the setting. Split parameterised multi-statement SQL into separate calls on
the same connection. If the statements must succeed or fail together, use a single
transaction on `client.conn` rather than separate `client.execute()` calls, which each
commit on success.

PostgreSQL does not accept bound parameters in DDL such as `CREATE TABLE ... DEFAULT :d`.
Use a fixed default in the schema or supply the value in a parameterised `INSERT`.

### Handling database errors

Use `exc.sqlstate` instead of `exc.pgcode` on psycopg 3 exceptions. For errors wrapped
by SQLAlchemy, use `exc.orig.sqlstate`. If you support both drivers, use
`exc.orig.diag.sqlstate` for PostgreSQL server errors.
