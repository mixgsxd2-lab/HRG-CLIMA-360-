"""
Acesso ao banco de dados.

- Com a variável DATABASE_URL (postgres://...): usa PostgreSQL (ex.: Neon, gratuito).
  Os dados ficam fora do servidor e não se perdem quando o Render reinicia.
- Sem DATABASE_URL: usa SQLite (um arquivo em DATA_DIR) — ideal para rodar no computador.

O resto do sistema escreve SQL com "?" e recebe as linhas como dicionários;
esta camada adapta para cada banco.
"""
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g

INVENTARIO_INICIAL = Path(__file__).resolve().parent / "inventario_inicial.json"

# Colunas do inventário (adicionadas também em bancos antigos, sem perder dados).
COLUNAS_EXTRAS = ("unidade", "fornecedor", "pavimento", "capacidade", "tipo", "marca",
                  "patrimonio", "valor_locacao")

CAMPOS_APARELHO = ("token", "nome", "codigo", "localizacao", "estado", "observacao",
                   *COLUNAS_EXTRAS)

_COLUNAS_TEXTO = "\n".join(f"    {c} TEXT NOT NULL DEFAULT ''," for c in COLUNAS_EXTRAS)

SCHEMA_SQLITE = f"""
CREATE TABLE IF NOT EXISTS aparelhos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    token         TEXT    NOT NULL UNIQUE,   -- usado no QR Code; nunca muda
    nome          TEXT    NOT NULL,
    codigo        TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    localizacao   TEXT    NOT NULL DEFAULT '',
    estado        TEXT    NOT NULL DEFAULT '',
    observacao    TEXT    NOT NULL DEFAULT '',
{_COLUNAS_TEXTO}
    criado_em     TEXT    NOT NULL,
    atualizado_em TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS historico (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    aparelho_id   INTEGER NOT NULL REFERENCES aparelhos(id) ON DELETE CASCADE,
    estado        TEXT    NOT NULL,
    observacao    TEXT    NOT NULL DEFAULT '',
    registrado_em TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_historico_aparelho ON historico(aparelho_id, registrado_em);
"""

SCHEMA_POSTGRES = f"""
CREATE TABLE IF NOT EXISTS aparelhos (
    id            SERIAL PRIMARY KEY,
    token         TEXT NOT NULL UNIQUE,
    nome          TEXT NOT NULL,
    codigo        TEXT NOT NULL,
    localizacao   TEXT NOT NULL DEFAULT '',
    estado        TEXT NOT NULL DEFAULT '',
    observacao    TEXT NOT NULL DEFAULT '',
{_COLUNAS_TEXTO}
    criado_em     TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_aparelhos_codigo ON aparelhos (lower(codigo));
CREATE TABLE IF NOT EXISTS historico (
    id            SERIAL PRIMARY KEY,
    aparelho_id   INTEGER NOT NULL REFERENCES aparelhos(id) ON DELETE CASCADE,
    estado        TEXT NOT NULL,
    observacao    TEXT NOT NULL DEFAULT '',
    registrado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_historico_aparelho ON historico(aparelho_id, registrado_em);
"""


def _erros_integridade():
    erros = [sqlite3.IntegrityError]
    try:
        import psycopg
        erros.append(psycopg.IntegrityError)
    except ImportError:
        pass
    return tuple(erros)


# Use em "except ErroIntegridade:" (código repetido etc.), vale para os dois bancos.
ErroIntegridade = _erros_integridade()


def agora_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def novo_token() -> str:
    return secrets.token_urlsafe(8)


def _linha_como_dict(cursor, linha):
    return {d[0]: v for d, v in zip(cursor.description, linha)}


class Banco:
    """Conexão com a mesma interface para SQLite e PostgreSQL."""

    def __init__(self, conn, postgres: bool):
        self.conn = conn
        self.postgres = postgres

    def _sql(self, sql: str) -> str:
        if self.postgres:
            # "?" -> "%s"; LIKE sem diferenciar maiúsculas (como no SQLite)
            sql = sql.replace("?", "%s").replace(" LIKE ", " ILIKE ")
        return sql

    def execute(self, sql, params=()):
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), params)
        return cur

    def executemany(self, sql, seq):
        cur = self.conn.cursor()
        cur.executemany(self._sql(sql), seq)
        return cur

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    @contextmanager
    def transacao(self):
        try:
            yield self
            self.commit()
        except Exception:
            self.rollback()
            raise

    def ajustar_sequencias(self):
        """Após inserir ids explícitos (restauração de backup), acerta os contadores do PostgreSQL."""
        if self.postgres:
            for tabela in ("aparelhos", "historico"):
                self.execute(
                    f"SELECT setval(pg_get_serial_sequence('{tabela}', 'id'),"
                    f" COALESCE((SELECT MAX(id) FROM {tabela}), 0) + 1, false)"
                )


# --------------------------------------------------------------------------- conexões

_pool = None


def _abrir_sqlite(caminho) -> Banco:
    conn = sqlite3.connect(caminho)
    conn.row_factory = _linha_como_dict
    conn.execute("PRAGMA foreign_keys = ON")
    return Banco(conn, postgres=False)


def _criar_pool(url: str):
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    return ConnectionPool(
        url, min_size=1, max_size=4, open=True, timeout=30,
        kwargs={"row_factory": dict_row},
        check=ConnectionPool.check_connection,  # reconecta se o banco gratuito "dormiu"
    )


def get_db() -> Banco:
    if "db" not in g:
        if _pool is not None:
            g.db = Banco(_pool.getconn(), postgres=True)
        else:
            g.db = _abrir_sqlite(current_app.config["DATABASE_PATH"])
    return g.db


def fechar_db(_exc=None):
    db = g.pop("db", None)
    if db is None:
        return
    if db.postgres:
        db.rollback()  # descarta transação não confirmada antes de devolver ao pool
        _pool.putconn(db.conn)
    else:
        db.conn.close()


# --------------------------------------------------------------------------- criação e carga

def _criar_tabelas(db: Banco):
    if db.postgres:
        db.execute(SCHEMA_POSTGRES)
        for col in COLUNAS_EXTRAS:
            db.execute(f"ALTER TABLE aparelhos ADD COLUMN IF NOT EXISTS {col} TEXT NOT NULL DEFAULT ''")
    else:
        db.conn.executescript(SCHEMA_SQLITE)
        existentes = {r["name"] for r in db.execute("PRAGMA table_info(aparelhos)")}
        for col in COLUNAS_EXTRAS:
            if col not in existentes:
                db.execute(f"ALTER TABLE aparelhos ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")


def carregar_inventario(db: Banco) -> int:
    """Popula o banco com o inventário oficial (tokens fixos: etiquetas impressas continuam válidas)."""
    ts = agora_iso()
    itens = json.loads(INVENTARIO_INICIAL.read_text("utf-8"))
    campos = CAMPOS_APARELHO + ("criado_em", "atualizado_em")
    db.executemany(
        f"INSERT INTO aparelhos ({','.join(campos)}) VALUES ({','.join('?' * len(campos))})",
        [tuple(item.get(c, "") for c in CAMPOS_APARELHO) + (ts, ts) for item in itens],
    )
    return len(itens)


def init_db(app):
    global _pool
    url = app.config.get("DATABASE_URL")
    if url:
        _pool = _criar_pool(url)
        conn = _pool.getconn()
        db = Banco(conn, postgres=True)
    else:
        _pool = None
        caminho = app.config["DATABASE_PATH"]
        caminho.parent.mkdir(parents=True, exist_ok=True)
        db = _abrir_sqlite(caminho)
    try:
        with db.transacao():
            if db.postgres:
                # evita que dois processos criem/carreguem ao mesmo tempo
                db.execute("SELECT pg_advisory_xact_lock(360360)")
            _criar_tabelas(db)
            vazio = db.execute("SELECT COUNT(*) AS n FROM aparelhos").fetchone()["n"] == 0
            if vazio and app.config.get("SEED_INVENTARIO") and INVENTARIO_INICIAL.exists():
                carregar_inventario(db)
    finally:
        if db.postgres:
            _pool.putconn(conn)
        else:
            db.conn.close()
    app.teardown_appcontext(fechar_db)
