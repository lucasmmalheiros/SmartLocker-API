# app/main.py

from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, engine
from .routers import dashboard, esp32


# =============================================================================
# CICLO DE VIDA DA APLICAÇÃO (LIFESPAN MANAGER)
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Gerenciador do ciclo de vida do FastAPI.
    
    Ação na Inicialização:
    - Executa 'Base.metadata.create_all(bind=engine)' para garantir que todas as
      tabelas do banco de dados SQLite/SQLAlchemy (locker, comandos_pendentes, tags,
      tag_locker_permissions, access_logs) existam antes de aceitar requisições.
    """
    # Cria as tabelas SQLite automaticamente caso ainda não tenham sido criadas
    Base.metadata.create_all(bind=engine)
    
    yield  # A aplicação roda e aceita chamadas HTTP durante este intervalo
    
    # Executado ao desligar o servidor (limpeza de conexões se necessário)


# =============================================================================
# 1. INSTANCIAÇÃO DA APLICAÇÃO FASTAPI COM METADADOS
# =============================================================================

app = FastAPI(
    title="Smart Locker API",
    description=(
        "API RESTful para controle, monitoramento e gerenciamento de armários inteligentes (Smart Lockers).\n\n"
        "Oferece suporte à integração de hardware via microcontrolador ESP32 e painel de controle Web Dashboard."
    ),
    version="3.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)


# =============================================================================
# 2. CONFIGURAÇÃO DO MIDDLEWARE CORS (Cross-Origin Resource Sharing)
# =============================================================================

# Permite que aplicações Web / Mobile em domínios ou portas distintas se comuniquem
# de forma transparente e segura com a API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Em ambiente de produção, pode ser restrito ao domínio exato do frontend
    allow_credentials=True,
    allow_methods=["*"],  # Permite requisições GET, POST, PUT, DELETE, PATCH, OPTIONS
    allow_headers=["*"],  # Permite envio de Authorization (Bearer Token), Content-Type, etc.
)


# =============================================================================
# 3. REGISTRO DOS ROTEADORES DE MÓDULOS (Dashboard e ESP32)
# =============================================================================

# Conecta o roteador de gerenciamento web da Dashboard (/dashboard/*)
app.include_router(dashboard.router)

# Conecta o roteador de integração do hardware ESP32 (/esp32/*)
app.include_router(esp32.router)


# =============================================================================
# 4. ENDPOINTS GLOBAIS DE DIAGNÓSTICO E SAÚDE DA API
# =============================================================================

@app.get("/", tags=["Diagnóstico & Saúde"])
def rota_raiz() -> Dict[str, Any]:
    """
    Endpoint de boas-vindas e identificação da API.
    """
    return {
        "sistema": "Smart Locker API",
        "versao": "3.0.0",
        "status": "Operacional",
        "Documentação Interativa Swagger UI": "/docs",
        "Documentação ReDoc":"/redoc"
    }


@app.get("/health", tags=["Diagnóstico & Saúde"])
def verificar_saude_api() -> Dict[str, Any]:
    """
    Endpoint de verificação de saúde (Health Check) do serviço.
    
    Retorna o status atual de funcionamento da API para sistemas de monitoramento de infraestrutura.
    """
    return {
        "status": "healthy",
        "mensagem": "Serviço ativo e operacional",
    }