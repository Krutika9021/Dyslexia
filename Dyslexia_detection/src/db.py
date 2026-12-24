import os
import psycopg2
import warnings


def get_connection():
    """Return a Postgres connection, or None when the DB is not configured.

    Fails closed: POSTGRES_DB, POSTGRES_USER and POSTGRES_PASSWORD must all be
    set — there is no default password. server.py treats a None return as
    'not configured': /my-result returns 503, and /save-data skips the DB
    upsert with a warning (the rest of the flow still works).
    """
    dbname = os.getenv("POSTGRES_DB")
    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD")
    if not (dbname and user and password):
        warnings.warn(
            "Postgres not configured: set POSTGRES_DB, POSTGRES_USER and "
            "POSTGRES_PASSWORD to enable database writes. DB is optional; "
            "the API still works without it.",
            stacklevel=2,
        )
        return None
    return psycopg2.connect(
        dbname=dbname,
        user=user,
        password=password,
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
    )
