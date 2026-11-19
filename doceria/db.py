"""Acesso ao banco de dados.

- Sem configuração: SQLite em instance/doceria.sqlite (bom para testar no computador).
- Com DATABASE_URL (ex.: Supabase): PostgreSQL via psycopg 3, com pool de conexões.

O resto do sistema escreve SQL com "?" como marcador; aqui ele é convertido para o
formato do Postgres. As linhas aceitam row["coluna"] e row[0] nos dois bancos.
"""
import atexit
import os
import sqlite3

import click
from flask import current_app, g
from flask.cli import with_appcontext

try:
    import psycopg
    from psycopg_pool import ConnectionPool
except ImportError:  # SQLite continua funcionando sem o psycopg instalado
    psycopg = None
    ConnectionPool = None

IntegrityError = (sqlite3.IntegrityError,) + ((psycopg.IntegrityError,) if psycopg else ())


class Row(dict):
    """Linha de resultado: row["name"], row.name (no Jinja) e row[0]."""

    __slots__ = ("_values",)

    def __init__(self, columns, values):
        super().__init__(zip(columns, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _sqlite_row(cursor, values):
    return Row([c[0] for c in cursor.description], values)


def _pg_row_factory(cursor):
    columns = [c.name for c in cursor.description] if cursor.description else []

    def make(values):
        return Row(columns, values)

    return make


class _Result:
    """Resultado de um INSERT no Postgres (RETURNING id) com a mesma cara do sqlite3."""

    def __init__(self, cursor, lastrowid):
        self._cursor = cursor
        self.lastrowid = lastrowid

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def __iter__(self):
        return iter(())


class Database:
    def __init__(self, conn, kind, pool=None):
        self.conn = conn
        self.kind = kind
        self.pool = pool

    def execute(self, sql, params=()):
        if self.kind == "sqlite":
            return self.conn.execute(sql, params)
        pg_sql = sql.replace("%", "%%").replace("?", "%s")
        wants_id = pg_sql.lstrip().upper().startswith("INSERT") and "RETURNING" not in pg_sql.upper()
        if wants_id:
            pg_sql += " RETURNING id"
            cur = self.conn.execute(pg_sql, params)
            return _Result(cur, cur.fetchone()[0])
        return self.conn.execute(pg_sql, params)

    def executescript(self, script):
        if self.kind == "sqlite":
            self.conn.executescript(script)
        else:
            self.conn.execute(script)

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        if self.kind == "sqlite" or self.pool is None:
            self.conn.close()  # sem pool (SQLite ou Vercel): fecha a conexão
            return
        try:
            self.conn.rollback()
        finally:
            self.pool.putconn(self.conn)


def _pool(app):
    pool = app.extensions.get("doceria_pool")
    if pool is None:
        if psycopg is None:
            raise RuntimeError("Para usar DATABASE_URL instale: pip install 'psycopg[binary]' psycopg-pool")
        pool = ConnectionPool(
            app.config["DATABASE_URL"],
            min_size=1,
            max_size=int(os.environ.get("DB_POOL_SIZE", 5)),
            # prepare_threshold=None: o pooler do Supabase (porta 6543) não aceita prepared statements
            kwargs=PG_OPTIONS,
            check=ConnectionPool.check_connection,
            open=True,
        )
        app.extensions["doceria_pool"] = pool
        atexit.register(pool.close)
    return pool


PG_OPTIONS = {"row_factory": _pg_row_factory, "prepare_threshold": None, "autocommit": False}


def connect(app):
    if app.config.get("DATABASE_URL"):
        if not app.config.get("DB_POOL", True):
            # Funções serverless (Vercel): uma conexão curta por acesso, via pooler do Supabase (porta 6543)
            if psycopg is None:
                raise RuntimeError("Instale: pip install 'psycopg[binary]'")
            return Database(psycopg.connect(app.config["DATABASE_URL"], connect_timeout=10, **PG_OPTIONS), "postgres")
        pool = _pool(app)
        return Database(pool.getconn(), "postgres", pool)
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = _sqlite_row
    conn.execute("PRAGMA foreign_keys = ON")
    return Database(conn, "sqlite")


def get_db():
    if "db" not in g:
        g.db = connect(current_app)
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def schema_file(kind):
    return "schema_postgres.sql" if kind == "postgres" else "schema.sql"


def _schema_ready(db):
    # tabela mais nova do esquema: se ela existe, o esquema inteiro já foi aplicado
    return db.execute("SELECT to_regclass('public.login_attempts')").fetchone()[0] is not None


def init_db(only_if_missing=False):
    db = get_db()
    if only_if_missing and db.kind == "postgres" and _schema_ready(db):
        return  # evita rodar o script de criação a cada vez que a função da Vercel liga
    try:
        with current_app.open_resource(schema_file(db.kind)) as f:
            db.executescript(f.read().decode("utf8"))
        db.commit()
    except Exception:
        # duas instâncias iniciando juntas podem disputar a criação das tabelas: se o esquema ficou pronto, segue
        db.rollback()
        if db.kind == "postgres" and _schema_ready(db):
            return
        raise


@click.command("init-db")
@with_appcontext
def init_db_command():
    """Cria as tabelas do banco (não apaga dados existentes)."""
    init_db()
    alvo = "PostgreSQL (DATABASE_URL)" if current_app.config.get("DATABASE_URL") else current_app.config["DATABASE"]
    click.echo("Banco de dados pronto: " + alvo)


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    if not app.config.get("DATABASE_URL"):
        os.makedirs(os.path.dirname(app.config["DATABASE"]) or ".", exist_ok=True)
    with app.app_context():
        init_db(only_if_missing=True)
