# app/main.py

from contextlib import asynccontextmanager
import socket
from typing import Any, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, engine
from .routers import dashboard, esp32


# =============================================================================
# DETECÇÃO DE IP DA REDE LOCAL E BANNER DE INICIALIZAÇÃO
# =============================================================================

def obter_ips_locais() -> list[str]:
    """
    Obtém uma lista com todos os endereços IP IPv4 associados às interfaces de rede da máquina (Wi-Fi/Ethernet).
    Utiliza sockets do sistema operacional para identificar os IPs ativos na LAN sem requerer bibliotecas externas.
    """
    ips = set()
    
    # 1. Identifica o IP da interface de rede local ativa enviando pacote de teste UDP (sem consumo de banda)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip_lan = s.getsockname()[0]
        s.close()
        if ip_lan and not ip_lan.startswith("127."):
            ips.add(ip_lan)
    except Exception:
        pass

    # 2. Busca outros IPs de interfaces de rede associados ao hostname da máquina
    try:
        _, _, ip_list = socket.gethostbyname_ex(socket.gethostname())
        for ip in ip_list:
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass

    return sorted(list(ips))


def exibir_banner_rotas(porta: int = 8000) -> None:
    """
    Exibe um banner formatado no terminal com as URLs completas das rotas /, /docs e /redoc
    acessíveis via Localhost e através dos IPs da rede local (para o ESP32 e a Dashboard).
    """
    ips_lan = obter_ips_locais()

    print("\n" + "=" * 70)
    print("🚀 SMART LOCKER API - SERVIÇO INICIADO COM SUCESSO!")
    print("=" * 70)
    
    print("\n 📍 ACESSO LOCALHOST (Nesta máquina):")
    print(f"    • Rota Raiz:  http://127.0.0.1:{porta}/")
    print(f"    • Swagger UI: http://127.0.0.1:{porta}/docs")
    print(f"    • ReDoc:      http://127.0.0.1:{porta}/redoc")

    if ips_lan:
        print("\n 🌐 ACESSO NA REDE LOCAL (ESP32 / Dispositivos na mesma Wi-Fi/LAN):")
        for ip in ips_lan:
            print(f"    • IP {ip}:")
            print(f"       - Rota Raiz:  http://{ip}:{porta}/")
            print(f"       - Swagger UI: http://{ip}:{porta}/docs")
            print(f"       - ReDoc:      http://{ip}:{porta}/redoc")
    else:
        print("\n 🌐 ACESSO NA REDE LOCAL:")
        print(f"    • Conecte-se pelo IP da máquina no formato: http://<SEU_IP_LOCAL>:{porta}/docs")

    print("\n" + "=" * 70 + "\n")


# =============================================================================
# CICLO DE VIDA DA APLICAÇÃO (LIFESPAN MANAGER)
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Gerenciador do ciclo de vida do FastAPI.
    
    Ação na Inicialização:
    1. Executa 'Base.metadata.create_all(bind=engine)' para garantir que todas as
       tabelas do banco de dados SQLite/SQLAlchemy (locker, comandos_pendentes, tags,
       tag_locker_permissions, access_logs) existam antes de aceitar requisições.
    2. Exibe no terminal o banner com todos os IPs locais da máquina e os links diretos para /, /docs e /redoc.
    """
    # Cria as tabelas SQLite automaticamente caso ainda não tenham sido criadas
    Base.metadata.create_all(bind=engine)
    
    # Exibe a lista de IPs e rotas disponíveis no terminal de execução
    exibir_banner_rotas(porta=8000)
    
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
        "Documentação ReDoc": "/redoc"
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