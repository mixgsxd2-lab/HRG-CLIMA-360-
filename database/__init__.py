"""Acesso ao banco SQLite."""
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from flask import current_app, g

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

EXEMPLOS = [
    ("AR-CONDICIONADO 001", "AC-001", "Térreo"),
    ("AR-CONDICIONADO 002", "AC-002", "Térreo"),
    ("SALA 01", "AC-003", "1º andar"),
    ("SALA 02", "AC-004", "1º andar"),
    ("RECEPÇÃO", "AC-005", "Entrada principal"),
    ("DIRETORIA", "AC-006", "2º andar"),
]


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


def init_db(app):
    caminho = app.config["DATABASE_PATH"]
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with closing(conectar(caminho)) as conn, conn:
        conn.executescript(SCHEMA)
        vazio = conn.execute("SELECT COUNT(*) FROM aparelhos").fetchone()[0] == 0
        if vazio and app.config.get("SEED_EXEMPLOS"):
            ts = agora_iso()
            conn.executemany(
                "INSERT INTO aparelhos (token, nome, codigo, localizacao, criado_em, atualizado_em)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                [(novo_token(), n, c, l, ts, ts) for n, c, l in EXEMPLOS],
            )
    app.teardown_appcontext(fechar_db)
