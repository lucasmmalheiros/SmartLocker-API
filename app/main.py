# app/main.py

from contextlib import asynccontextmanager
import os
import socket
from typing import Any, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, engine
from .routers import dashboard, esp32


# =============================================================================
# DETECÇÃO DE IP DA REDE LOCAL E BANNER DE INICIALIZAÇÃO (MULTIPLATAFORMA)
# =============================================================================

def obter_ips_locais() -> list[str]:
    """
    Obtém uma lista com todos os endereços IP IPv4 associados às interfaces de rede da máquina (Wi-Fi/Ethernet).
    
    Proteção Multiplataforma:
    Envolve todas as chamadas de socket em blocos try/except para tratar 'socket.gaierror' e 'OSError',
    evitando que a API falhe na inicialização em ambientes com restrição de rede como o Termux no Android.
    """
    ips = set()
    
    # Método 1: Identifica o IP da interface de rede local ativa enviando um pacote UDP de teste (sem consumo de banda)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip_lan = s.getsockname()[0]
        s.close()
        if ip_lan and not ip_lan.startswith("127."):
            ips.add(ip_lan)
    except (socket.error, OSError):
        # Falha silenciosa caso a interface de rede não permita conexão UDP de teste
        pass

    # Método 2: Busca outros IPs de interfaces de rede associados ao hostname da máquina
    try:
        hostname = socket.gethostname()
        _, _, ip_list = socket.gethostbyname_ex(hostname)
        for ip in ip_list:
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except (socket.gaierror, socket.error, OSError):
        # Trata a exceção de resolução de DNS/hostname comum no Termux do Android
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
       tabelas do banco de dados SQLite/SQLAlchemy existam no arquivo configurado em database.py.
    2. Exibe no terminal o banner com os IPs da máquina e os links das rotas de documentação.
    """
    # Cria as tabelas SQLite no banco de dados
    Base.metadata.create_all(bind=engine)
    
    # Obtém a porta configurada no ambiente ou assume 8000 por padrão
    porta_servidor = int(os.getenv("PORT", 8000))
    
    # Exibe a lista de IPs e rotas disponíveis no terminal
    exibir_banner_rotas(porta=porta_servidor)
    
    yield  # A aplicação roda e aceita chamadas HTTP durante este intervalo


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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =============================================================================
# 3. REGISTRO DOS ROTEADORES DE MÓDULOS (Dashboard e ESP32)
# =============================================================================

app.include_router(dashboard.router)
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
    """
    return {
        "status": "healthy",
        "mensagem": "Serviço ativo e operacional",
    }