# app/database.py

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# -----------------------------------------------------------------------------
# CONFIGURAÇÃO DE CONEXÃO COM O BANCO DE DADOS
# -----------------------------------------------------------------------------
# Define o caminho do arquivo do banco de dados relacional SQLite local.
# O arquivo 'smartlocker.db' é gerado automaticamente na raiz do projeto.
DATABASE_URL = "sqlite:///./smartlocker.db"

# Inicialização do mecanismo (Engine) do SQLAlchemy.
# O parâmetro 'connect_args={"check_same_thread": False}' é indispensável ao trabalhar
# com SQLite no framework FastAPI, pois o FastAPI processa requisições HTTP de forma
# assíncrona/multithreaded. Por padrão, o SQLite impede que uma mesma conexão seja
# compartilhada entre threads distintas; desativar essa checagem previne exceções em tempo de execução.
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
)

# -----------------------------------------------------------------------------
# FABRICA DE SESSÕES (SESSIONMAKER)
# -----------------------------------------------------------------------------
# Configuração do construtor de sessões do SQLAlchemy para interação com a base.
# - autocommit=False: Exige que transações de escrita (INSERT, UPDATE, DELETE) sejam
#   confirmadas explicitamente com 'db.commit()', garantindo a atomicidade das operações.
# - autoflush=False: Impede o envio prévio automático de alterações ao banco antes
#   de consultas explícitas, oferecendo controle manual sobre a persistência de dados.
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

# Instância declarativa base para o Mapeamento Objeto-Relacional (ORM).
# Todos os modelos de tabela definidos em 'models.py' herdarão desta classe.
Base = declarative_base()


# -----------------------------------------------------------------------------
# GERENCIADOR DE SESSÃO POR REQUISIÇÃO (DEPENDENCY INJECTION)
# -----------------------------------------------------------------------------
def get_db():
    """
    Função geradora responsável por injetar a sessão de banco de dados nas rotas do FastAPI.
    
    Funcionamento:
    1. Instancia uma nova conexão isolada ('SessionLocal()') para a requisição que chegou.
    2. Utiliza 'yield' para disponibilizar a sessão para o manipulador da rota.
    3. O bloco 'finally' assegura que, independentemente de a requisição ser concluída com
       sucesso ou interrompida por erro, a sessão seja encerrada ('db.close()'),
       evitando vazamentos de memória e bloqueios de conexão no SQLite.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()