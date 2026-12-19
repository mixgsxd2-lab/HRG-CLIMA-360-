"""Acesso ao banco SQLite."""
import json
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g

INVENTARIO_INICIAL = Path(__file__).resolve().parent / "inventario_inicial.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS aparelhos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    token         TEXT    NOT NULL UNIQUE,   -- usado no QR Code; nunca muda
    nome          TEXT    NOT NULL,
    codigo        TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    localizacao   TEXT    NOT NULL DEFAULT '',
    estado        TEXT    NOT NULL DEFAULT '',
    observacao    TEXT    NOT NULL DEFAULT '',
    criado_em     TEXT    NOT NULL,
    atualizado_em TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS historico (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    aparelho_id  INTEGER NOT NULL REFERENCES aparelhos(id) ON DELETE CASCADE,
    estado       TEXT    NOT NULL,
    observacao   TEXT    NOT NULL DEFAULT '',
    registrado_em TEXT   NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_historico_aparelho ON historico(aparelho_id, registrado_em);
"""

# Colunas do inventário (adicionadas também em bancos antigos, sem perder dados).
COLUNAS_EXTRAS = ("unidade", "fornecedor", "pavimento", "capacidade", "tipo", "marca",
                  "patrimonio", "valor_locacao")

CAMPOS_APARELHO = ("token", "nome", "codigo", "localizacao", "estado", "observacao",
                   *COLUNAS_EXTRAS)


def agora_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def novo_token() -> str:
    return secrets.token_urlsafe(8)


def conectar(caminho) -> sqlite3.Connection:
    conn = sqlite3.connect(caminho)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = conectar(current_app.config["DATABASE_PATH"])
    return g.db


def fechar_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _migrar(conn):
    existentes = {r["name"] for r in conn.execute("PRAGMA table_info(aparelhos)")}
    for col in COLUNAS_EXTRAS:
        if col not in existentes:
            conn.execute(f"ALTER TABLE aparelhos ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")


def carregar_inventario(conn):
    """Popula o banco com o inventário oficial (tokens fixos: etiquetas impressas continuam válidas)."""
    ts = agora_iso()
    itens = json.loads(INVENTARIO_INICIAL.read_text("utf-8"))
    campos = CAMPOS_APARELHO + ("criado_em", "atualizado_em")
    conn.executemany(
        f"INSERT INTO aparelhos ({','.join(campos)}) VALUES ({','.join('?' * len(campos))})",
        [tuple(item.get(c, "") for c in CAMPOS_APARELHO) + (ts, ts) for item in itens],
    )
    return len(itens)


def init_db(app):
    caminho = app.config["DATABASE_PATH"]
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with closing(conectar(caminho)) as conn, conn:
        conn.executescript(SCHEMA)
        _migrar(conn)
        vazio = conn.execute("SELECT COUNT(*) FROM aparelhos").fetchone()[0] == 0
        if vazio and app.config.get("SEED_INVENTARIO") and INVENTARIO_INICIAL.exists():
            carregar_inventario(conn)
    app.teardown_appcontext(fechar_db)
