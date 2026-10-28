# app/database.py

import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# -----------------------------------------------------------------------------
# CONFIGURAÇÃO DE CONEXÃO COM O BANCO DE DADOS (MULTIPLATAFORMA)
# -----------------------------------------------------------------------------
# Ancora o caminho absoluto do arquivo do banco SQLite no diretório raiz do projeto.
# Isso impede que o Termux/Linux crie um arquivo 'smartlocker.db' em diretórios indesejados
# caso o servidor Uvicorn seja iniciado fora da pasta raiz da aplicação.
BASE_DIR = Path(__file__).resolve().parent.parent
DB_FILE = BASE_DIR / "smartlocker.db"

# Permite utilizar variáveis de ambiente (ex: DATABASE_URL) ou assume o SQLite local no caminho absoluto
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DB_FILE}")

# Aplica parâmetros específicos de conexão caso o banco utilizado seja o SQLite
engine_kwargs = {}
if "sqlite" in DATABASE_URL:
    engine_kwargs["connect_args"] = {"check_same_thread": False}

# Inicialização do mecanismo (Engine) do SQLAlchemy.
engine = create_engine(
    DATABASE_URL,
    **engine_kwargs
)

# -----------------------------------------------------------------------------
# FÁBRICA DE SESSÕES (SESSIONMAKER)
# -----------------------------------------------------------------------------
# Configuração do construtor de sessões do SQLAlchemy para interação com a base.
# - autocommit=False: Exige confirmação explícita com 'db.commit()'.
# - autoflush=False: Oferece controle manual sobre o envio de dados antes de consultas.
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

# Instância declarativa base para o Mapeamento Objeto-Relacional (ORM).
Base = declarative_base()


# -----------------------------------------------------------------------------
# GERENCIADOR DE SESSÃO POR REQUISIÇÃO (DEPENDENCY INJECTION)
# -----------------------------------------------------------------------------
def get_db():
    """
    Função geradora responsável por injetar a sessão de banco de dados nas rotas do FastAPI.
    Encerra a conexão automaticamente no bloco 'finally', prevenindo bloqueios no SQLite.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()