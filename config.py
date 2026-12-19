"""Configurações do sistema, lidas de variáveis de ambiente."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _carregar_env_local():
    """Lê um arquivo .env simples (CHAVE=valor) para uso local, sem dependências."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for linha in env_path.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip())


_carregar_env_local()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

    # Endereço público usado nos QR Codes. O Render define RENDER_EXTERNAL_URL sozinho.
    BASE_URL = (os.environ.get("BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")

    # Banco PostgreSQL (ex.: Neon gratuito). Se vazio, usa SQLite em DATA_DIR.
    DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

    # Pasta do banco SQLite. Em produção com disco persistente, aponte para o mount (ex.: /var/data).
    DATA_DIR = Path(os.environ.get("DATA_DIR") or (BASE_DIR / "database"))
    DATABASE_PATH = DATA_DIR / "aparelhos.db"

    NOME_ESTABELECIMENTO = os.environ.get("NOME_ESTABELECIMENTO", "HRG Clima 360")
    TIMEZONE = os.environ.get("TIMEZONE", "America/Sao_Paulo")
    # 1 = carrega o inventário oficial (database/inventario_inicial.json) quando o banco está vazio
    SEED_INVENTARIO = os.environ.get("SEED_INVENTARIO", os.environ.get("SEED_EXEMPLOS", "1")) == "1"

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = bool(os.environ.get("RENDER"))  # HTTPS no Render
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12  # 12 horas
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # upload de backup até 5 MB
