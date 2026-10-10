
from datetime import datetime, timedelta
import hashlib
import json
import os
import secrets
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from .database import Base, engine, get_db
from . import models
from .schemas import (
    AccessLogCreate,
    AccessRequest,
    LockerCreate,
    LockerEvent,
    LockerUpdate,
    TagCreate,
    TagPermissionCreate,
    TagUpdateStatus,
    ComandoCreate,
    ComandoStatusUpdate,
    ComandoResolucaoManual,
    LeituraTemporariaCreate,
    Esp32LockerCreate,
    Esp32LockerResponse,
    Esp32TagCreate,
    Esp32LogCreate,
    Esp32LockerState,
    Esp32ComandoResponse,
    Esp32ComandoConclusao,
    Esp32LeituraTemporariaCreate,
)

FUSO_HORARIO = ZoneInfo("America/Sao_Paulo")
TEMPO_MAXIMO_COMANDO_SEGUNDOS = 30
TEMPO_MAXIMO_SEM_SINAL_SEGUNDOS = 90


def _token_dispositivo(x_device_token: str | None, authorization: str | None = None) -> str | None:
    """Aceita o cabeçalho legado X-Device-Token ou Authorization: Bearer usado pelo firmware."""
    if x_device_token and x_device_token.strip():
        return x_device_token.strip()
    if authorization:
        esquema, _, credencial = authorization.partition(" ")
        if esquema.lower() == "bearer" and credencial.strip():
            return credencial.strip()
    return None


def agora_local() -> datetime:
    """Retorna a data e hora atuais no horário de Brasília."""
    return datetime.now(FUSO_HORARIO)


def normalizar_data(data: datetime) -> datetime:
    """Interpreta datas sem fuso como Brasília e converte as demais."""
    if data.tzinfo is None:
        return data.replace(tzinfo=FUSO_HORARIO)

    return data.astimezone(FUSO_HORARIO)


def data_para_banco(data: datetime) -> datetime:
    """Converte para horário de Brasília sem tzinfo para o SQLite atual."""
    return normalizar_data(data).replace(tzinfo=None)


app = FastAPI(
    title="Smart Locker API",
    description="API do sistema Smart Locker",
    version="2.1.0",
)


# Protecao de compatibilidade: endpoints legados globais nao podem ser usados
# para contornar o escopo por armario da Dashboard. A Dashboard deve usar /dashboard/*.
ROTAS_LEGADAS_BLOQUEADAS = (
    "/lockers", "/locker", "/tags", "/access", "/access-logs",
    "/comandos", "/leituras-temporarias",
)

@app.middleware("http")
async def proteger_rotas_legadas_e_dispositivos(request: Request, call_next):
    path = request.url.path.rstrip("/") or "/"
    metodo = request.method.upper()

    # Rotas antigas de gerenciamento expunham dados globais sem token.
    # Rotas /dashboard e /esp32 possuem contratos separados.
    if not path.startswith("/dashboard") and not path.startswith("/esp32"):
        bloqueada = any(
            path == base or path.startswith(base + "/")
            for base in ROTAS_LEGADAS_BLOQUEADAS
        )
        if not bloqueada and path.startswith("/lockers/"):
            bloqueada = True
        if bloqueada:
            return JSONResponse(
                status_code=410,
                content={
                    "detail": "Endpoint legado desativado. Use as rotas /dashboard autenticadas; rotas /esp32 sao exclusivas do dispositivo."
                },
            )

    # Cada ESP32 usa token individual configurado em SMARTLOCKER_ESP32_TOKENS
    # como JSON {"MAC": "token"}. Para rotas com MAC no caminho, ele e extraido
    # da URL. Rotas sem MAC no caminho exigem X-Device-MAC.
    if path.startswith("/esp32/") and path != "/esp32/lockers/configurar-senha":
        try:
            tokens = json.loads(os.getenv("SMARTLOCKER_ESP32_TOKENS", "{}"))
        except json.JSONDecodeError:
            tokens = {}
        partes = path.split("/")
        mac = None
        if len(partes) >= 4 and partes[2] == "lockers":
            mac = partes[3]
        if not mac:
            mac = request.headers.get("X-Device-MAC")
        token = _token_dispositivo(
            request.headers.get("X-Device-Token"),
            request.headers.get("Authorization"),
        )
        esperado = tokens.get(mac.strip().upper()) if isinstance(tokens, dict) and mac else None
        if not esperado or not token or not secrets.compare_digest(str(esperado), token):
            return JSONResponse(
                status_code=401,
                content={"detail": "Credencial individual do ESP32 ausente ou invalida"},
            )

    return await call_next(request)

# A criação de tabelas foi removida da importação da API para evitar
# alterações acidentais no banco durante a revisão. A inicialização do
# banco será feita explicitamente quando o projeto estiver pronto.


# ==================================================
# FUNÇÕES AUXILIARES
# ==================================================

def obter_locker(locker_id: int, db: Session):
    locker = db.query(models.Locker).filter(
        models.Locker.id == locker_id
    ).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Armário não encontrado",
        )

    return locker


def obter_tag(uid: str, db: Session):
    tag = db.query(models.Tag).filter(
        models.Tag.uid == uid
    ).first()

    if tag is None:
        raise HTTPException(
            status_code=404,
            detail="TAG não encontrada",
        )

    return tag


def registrar_log(
    db: Session,
    evento: str,
    locker_id: int | None = None,
    tag_uid: str | None = None,
):
    log = models.AccessLog(
        locker_id=locker_id,
        tag_uid=tag_uid,
        evento=evento,
    )
    db.add(log)
    return log


def tag_tem_acesso(tag, locker_id: int, db: Session) -> bool:
    if not tag.ativa:
        return False

    # ADMIN ativo tem acesso a todos os armários,
    # inclusive aos que forem cadastrados no futuro.
    if tag.tipo == "ADMIN":
        return True

    permissao = db.query(
        models.TagLockerPermission
    ).filter(
        models.TagLockerPermission.tag_id == tag.id,
        models.TagLockerPermission.locker_id == locker_id,
    ).first()

    return permissao is not None


# ==================================================
# INÍCIO
# ==================================================



# ==================================================
# AUTENTICACAO SIMPLES DA DASHBOARD POR ARMARIO
# ==================================================

class ConfigurarSenhaArmario(BaseModel):
    mac_address: str = Field(min_length=1, max_length=17)
    nome: str = Field(min_length=1, max_length=100)
    senha_maquina: str = Field(min_length=8, max_length=128)
    configuracoes: dict = Field(default_factory=dict)


class AutenticarDashboard(BaseModel):
    mac_address: str = Field(min_length=1, max_length=17)
    senha_maquina: str = Field(min_length=1, max_length=128)


def _sha256(valor: str) -> str:
    return hashlib.sha256(valor.encode("utf-8")).hexdigest()


def _configuracoes_auth(locker) -> dict:
    cfg = dict(locker.configuracoes or {})
    auth = cfg.get("dashboard_auth")
    return dict(auth) if isinstance(auth, dict) else {}


@app.post("/esp32/lockers/configurar-senha")
def configurar_senha_armario(
    dados: ConfigurarSenhaArmario,
    x_device_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Recebe a configuração inicial autenticada com a credencial do ESP32."""
    mac = dados.mac_address.strip().upper()
    # A configuracao inicial exige a credencial individual do ESP32.
    # SMARTLOCKER_ESP32_TOKENS deve ser um JSON: {"MAC": "token-secreto"}.
    try:
        tokens_dispositivos = json.loads(os.getenv("SMARTLOCKER_ESP32_TOKENS", "{}"))
    except json.JSONDecodeError:
        tokens_dispositivos = {}
    token_esperado = tokens_dispositivos.get(mac) if isinstance(tokens_dispositivos, dict) else None
    token_recebido = _token_dispositivo(x_device_token, authorization)
    if not token_esperado or not token_recebido or not secrets.compare_digest(str(token_esperado), token_recebido):
        raise HTTPException(status_code=401, detail="Credencial do ESP32 inválida")

    locker = db.query(models.Locker).filter(models.Locker.mac_address == mac).first()
    if locker is not None and _configuracoes_auth(locker).get("senha_configurada"):
        raise HTTPException(status_code=409, detail="A senha deste armário já foi configurada")

    if locker is None:
        locker = models.Locker(
            mac_address=mac, nome=dados.nome.strip(),
            configuracoes=dict(dados.configuracoes), ativo=True,
        )
        db.add(locker)
    else:
        locker.nome = dados.nome.strip()
        locker.ativo = True
        locker.configuracoes = dict(dados.configuracoes or {})

    cfg = dict(locker.configuracoes or {})
    cfg["dashboard_auth"] = {
        "senha_hash": _sha256(dados.senha_maquina),
        "senha_configurada": True,
        "token_hash": None,
    }
    locker.configuracoes = cfg
    db.commit()
    db.refresh(locker)
    return {"message": "Configuração recebida", "locker_id": locker.id, "mac_address": mac}


@app.post("/dashboard/autenticar")
def autenticar_dashboard(dados: AutenticarDashboard, db: Session = Depends(get_db)):
    """Valida a senha do armário e emite um token aleatório para a Dashboard."""
    mac = dados.mac_address.strip().upper()
    locker = db.query(models.Locker).filter(models.Locker.mac_address == mac).first()
    if locker is None or not locker.ativo:
        raise HTTPException(status_code=401, detail="MAC ou senha inválidos")

    auth = _configuracoes_auth(locker)
    senha_hash = auth.get("senha_hash")
    if not senha_hash or not secrets.compare_digest(str(senha_hash), _sha256(dados.senha_maquina)):
        raise HTTPException(status_code=401, detail="MAC ou senha inválidos")

    token = secrets.token_urlsafe(32)
    auth["token_hash"] = _sha256(token)
    cfg = dict(locker.configuracoes or {})
    cfg["dashboard_auth"] = auth
    locker.configuracoes = cfg
    db.commit()
    return {"access_token": token, "token_type": "bearer", "locker_id": locker.id, "expires_in": None}


def verificar_token_dashboard(authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    """Valida o token atual da Dashboard e retorna o armário vinculado."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token Bearer obrigatório")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Token Bearer obrigatório")
    token_hash = _sha256(token)
    # Primeira implementação simples: tokens são armazenados por armário no JSON.
    lockers = db.query(models.Locker).filter(models.Locker.ativo.is_(True)).all()
    for locker in lockers:
        auth = _configuracoes_auth(locker)
        esperado = auth.get("token_hash")
        if esperado and secrets.compare_digest(str(esperado), token_hash):
            return locker
    raise HTTPException(status_code=401, detail="Token inválido ou revogado")


@app.get("/dashboard/meu-armario")
def dashboard_meu_armario(locker=Depends(verificar_token_dashboard)):
    """Retorna apenas os dados básicos do armário autenticado."""
    return {"locker_id": locker.id, "identificador": locker.identificador, "mac_address": locker.mac_address, "nome": locker.nome, "ativo": locker.ativo}


@app.get("/")
def root():
    return {
        "message": "Smart Locker API funcionando!",
        "version": "2.1.0",
    }


# ==================================================
# ARMÁRIOS
# ==================================================

@app.post("/lockers")
def criar_locker(
    dados: LockerCreate,
    db: Session = Depends(get_db),
):
    locker = models.Locker(
        nome=dados.nome,
        configuracoes=dados.configuracoes,
        porta_fechada=dados.porta_fechada,
        trava_aberta=dados.trava_aberta,
    )

    db.add(locker)
    db.commit()
    db.refresh(locker)

    return locker


@app.get("/lockers")
def listar_lockers(db: Session = Depends(get_db)):
    return db.query(models.Locker).order_by(
        models.Locker.id
    ).all()


@app.get("/lockers/{locker_id}")
def consultar_locker(
    locker_id: int,
    db: Session = Depends(get_db),
):
    return obter_locker(locker_id, db)


@app.patch("/lockers/{locker_id}")
def atualizar_locker(
    locker_id: int,
    dados: LockerUpdate,
    db: Session = Depends(get_db),
):
    locker = obter_locker(locker_id, db)
    alteracoes = dados.model_dump(exclude_unset=True)

    eventos = []

    if (
        "porta_fechada" in alteracoes
        and alteracoes["porta_fechada"] is not None
        and locker.porta_fechada != alteracoes["porta_fechada"]
    ):
        eventos.append(
            "PORTA_FECHADA"
            if alteracoes["porta_fechada"]
            else "PORTA_ABERTA"
        )

    if (
        "trava_aberta" in alteracoes
        and alteracoes["trava_aberta"] is not None
        and locker.trava_aberta != alteracoes["trava_aberta"]
    ):
        eventos.append(
            "TRAVA_ABERTA"
            if alteracoes["trava_aberta"]
            else "TRAVA_FECHADA"
        )

    for campo, valor in alteracoes.items():
        setattr(locker, campo, valor)

    for evento in eventos:
        registrar_log(
            db,
            evento=evento,
            locker_id=locker.id,
        )

    db.commit()
    db.refresh(locker)

    return locker


# Rotas antigas mantidas temporariamente para compatibilidade.

@app.post("/locker")
def criar_locker_legado(
    dados: LockerCreate,
    db: Session = Depends(get_db),
):
    return criar_locker(dados, db)


@app.get("/locker")
def consultar_primeiro_locker(
    db: Session = Depends(get_db),
):
    locker = db.query(models.Locker).order_by(
        models.Locker.id
    ).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Armário não encontrado",
        )

    return locker


@app.patch("/locker")
def atualizar_primeiro_locker(
    dados: LockerUpdate,
    db: Session = Depends(get_db),
):
    locker = db.query(models.Locker).order_by(
        models.Locker.id
    ).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Armário não encontrado",
        )

    return atualizar_locker(locker.id, dados, db)


# ==================================================
# TAGS
# ==================================================

@app.post("/tags")
def criar_tag(
    dados: TagCreate,
    db: Session = Depends(get_db),
):
    uid = dados.uid.strip()

    if not uid:
        raise HTTPException(
            status_code=422,
            detail="UID da TAG não pode ser vazio",
        )

    existente = db.query(models.Tag).filter(
        models.Tag.uid == uid
    ).first()

    if existente:
        raise HTTPException(
            status_code=409,
            detail="TAG já cadastrada",
        )

    tag = models.Tag(
        uid=uid,
        tipo=dados.tipo,
        ativa=True,
    )

    db.add(tag)
    db.flush()

    registrar_log(
        db,
        evento=(
            "TAG_ADMIN_CADASTRADA"
            if dados.tipo == "ADMIN"
            else "TAG_CADASTRADA"
        ),
        tag_uid=uid,
    )

    db.commit()
    db.refresh(tag)

    return tag


@app.get("/tags")
def listar_tags(
    locker_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    consulta = db.query(models.Tag)

    if locker_id is not None:
        obter_locker(locker_id, db)

        permissoes = db.query(
            models.TagLockerPermission.tag_id
        ).filter(
            models.TagLockerPermission.locker_id == locker_id
        )

        consulta = consulta.filter(
            (models.Tag.tipo == "ADMIN")
            | (models.Tag.id.in_(permissoes))
        )

    return consulta.order_by(models.Tag.id).all()


@app.get("/tags/{uid}")
def buscar_tag(
    uid: str,
    db: Session = Depends(get_db),
):
    return obter_tag(uid, db)


@app.patch("/tags/{uid}/desativar")
def desativar_tag(
    uid: str,
    db: Session = Depends(get_db),
):
    tag = obter_tag(uid, db)

    if not tag.ativa:
        raise HTTPException(
            status_code=400,
            detail="TAG já está desativada",
        )

    tag.ativa = False

    registrar_log(
        db,
        evento="TAG_DESATIVADA",
        tag_uid=tag.uid,
    )

    db.commit()
    db.refresh(tag)

    return tag


@app.patch("/tags/{uid}/reativar")
def reativar_tag(
    uid: str,
    db: Session = Depends(get_db),
):
    tag = obter_tag(uid, db)

    if tag.ativa:
        raise HTTPException(
            status_code=400,
            detail="TAG já está ativa",
        )

    tag.ativa = True

    registrar_log(
        db,
        evento="TAG_REATIVADA",
        tag_uid=tag.uid,
    )

    db.commit()
    db.refresh(tag)

    return tag


@app.patch("/tags/{uid}/status")
def atualizar_status_tag(
    uid: str,
    dados: TagUpdateStatus,
    db: Session = Depends(get_db),
):
    tag = obter_tag(uid, db)

    if tag.ativa == dados.ativa:
        return tag

    tag.ativa = dados.ativa

    registrar_log(
        db,
        evento=(
            "TAG_REATIVADA"
            if dados.ativa
            else "TAG_DESATIVADA"
        ),
        tag_uid=tag.uid,
    )

    db.commit()
    db.refresh(tag)

    return tag


# ==================================================
# PERMISSÕES DAS TAGS
# ==================================================

@app.post("/tags/{uid}/permissoes")
def conceder_permissao(
    uid: str,
    dados: TagPermissionCreate,
    db: Session = Depends(get_db),
):
    tag = obter_tag(uid, db)
    obter_locker(dados.locker_id, db)

    if tag.tipo == "ADMIN":
        return {
            "message": "ADMIN já tem acesso a todos os armários",
            "tag_uid": tag.uid,
        }

    existente = db.query(
        models.TagLockerPermission
    ).filter(
        models.TagLockerPermission.tag_id == tag.id,
        models.TagLockerPermission.locker_id == dados.locker_id,
    ).first()

    if existente:
        raise HTTPException(
            status_code=409,
            detail="TAG já possui acesso a este armário",
        )

    permissao = models.TagLockerPermission(
        tag_id=tag.id,
        locker_id=dados.locker_id,
    )

    db.add(permissao)
    db.commit()
    db.refresh(permissao)

    return permissao


@app.get("/tags/{uid}/permissoes")
def listar_permissoes(
    uid: str,
    db: Session = Depends(get_db),
):
    tag = obter_tag(uid, db)

    if tag.tipo == "ADMIN":
        return {
            "tag_uid": tag.uid,
            "tipo": "ADMIN",
            "acesso": "TODOS_OS_ARMARIOS",
            "lockers": db.query(models.Locker).order_by(
                models.Locker.id
            ).all(),
        }

    return db.query(
        models.TagLockerPermission
    ).filter(
        models.TagLockerPermission.tag_id == tag.id
    ).all()


@app.delete("/tags/{uid}/permissoes/{locker_id}")
def remover_permissao(
    uid: str,
    locker_id: int,
    db: Session = Depends(get_db),
):
    tag = obter_tag(uid, db)

    if tag.tipo == "ADMIN":
        raise HTTPException(
            status_code=400,
            detail="ADMIN tem acesso global; não há permissão individual para remover",
        )

    permissao = db.query(
        models.TagLockerPermission
    ).filter(
        models.TagLockerPermission.tag_id == tag.id,
        models.TagLockerPermission.locker_id == locker_id,
    ).first()

    if permissao is None:
        raise HTTPException(
            status_code=404,
            detail="Permissão não encontrada",
        )

    db.delete(permissao)
    db.commit()

    return {"message": "Permissão removida"}


# ==================================================
# AUTORIZAÇÃO DE ACESSO
# ==================================================

@app.post("/access")
def verificar_acesso(
    dados: AccessRequest,
    db: Session = Depends(get_db),
):
    locker = obter_locker(dados.locker_id, db)

    if not locker.ativo:
        registrar_log(
            db,
            evento="ACESSO_NEGADO",
            locker_id=locker.id,
            tag_uid=dados.tag_uid,
        )
        db.commit()
        return {
            "autorizado": False,
            "motivo": "ARMARIO_DESATIVADO",
            "locker_id": locker.id,
        }

    tag = db.query(models.Tag).filter(
        models.Tag.uid == dados.tag_uid.strip()
    ).first()

    if tag is None:
        autorizado = False
        motivo = "TAG_NAO_CADASTRADA"
    elif not tag.ativa:
        autorizado = False
        motivo = "TAG_DESATIVADA"
    elif not tag_tem_acesso(tag, dados.locker_id, db):
        autorizado = False
        motivo = "TAG_SEM_PERMISSAO_PARA_ESTE_ARMARIO"
    else:
        autorizado = True
        motivo = "TAG_AUTORIZADA"

    registrar_log(
        db,
        evento=(
            "ACESSO_AUTORIZADO"
            if autorizado
            else "ACESSO_NEGADO"
        ),
        locker_id=dados.locker_id,
        tag_uid=dados.tag_uid,
    )

    db.commit()

    return {
        "autorizado": autorizado,
        "motivo": motivo,
        "locker_id": dados.locker_id,
    }


# ==================================================
# HISTÓRICO
# ==================================================

@app.post("/access-logs")
def criar_access_log(
    dados: AccessLogCreate,
    db: Session = Depends(get_db),
):
    if dados.locker_id is not None:
        obter_locker(dados.locker_id, db)

    log = models.AccessLog(
        tag_uid=dados.tag_uid,
        locker_id=dados.locker_id,
        evento=dados.evento,
    )

    db.add(log)
    db.commit()
    db.refresh(log)

    return log


@app.get("/access-logs")
def listar_access_logs(
    locker_id: int | None = Query(default=None),
    limite: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    consulta = db.query(models.AccessLog)

    if locker_id is not None:
        obter_locker(locker_id, db)
        consulta = consulta.filter(
            models.AccessLog.locker_id == locker_id
        )

    return consulta.order_by(
        models.AccessLog.id.desc()
    ).limit(limite).all()


@app.get("/lockers/{locker_id}/logs")
def listar_logs_locker(
    locker_id: int,
    limite: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    obter_locker(locker_id, db)

    return db.query(models.AccessLog).filter(
        models.AccessLog.locker_id == locker_id
    ).order_by(
        models.AccessLog.id.desc()
    ).limit(limite).all()


# ==================================================
# EVENTOS DO ARMÁRIO
# ==================================================

@app.post("/lockers/{locker_id}/events")
def registrar_evento_locker(
    locker_id: int,
    dados: LockerEvent,
    db: Session = Depends(get_db),
):
    locker = obter_locker(locker_id, db)

    if dados.evento == "PORTA_ABERTA":
        locker.porta_fechada = False
    elif dados.evento == "PORTA_FECHADA":
        locker.porta_fechada = True
    elif dados.evento == "TRAVA_ABERTA":
        locker.trava_aberta = True
    elif dados.evento == "TRAVA_FECHADA":
        locker.trava_aberta = False

    registrar_log(
        db,
        evento=dados.evento,
        locker_id=locker.id,
    )

    db.commit()
    db.refresh(locker)

    return {
        "message": "Evento registrado",
        "locker": locker,
    }


@app.post("/locker/events")
def registrar_evento_legado(
    dados: LockerEvent,
    db: Session = Depends(get_db),
):
    locker = db.query(models.Locker).order_by(
        models.Locker.id
    ).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Armário não encontrado",
        )

    return registrar_evento_locker(locker.id, dados, db)


# ==================================================
# COMANDOS PENDENTES
# ==================================================

@app.post("/lockers/{locker_id}/comandos")
def criar_comando(
    locker_id: int,
    dados: ComandoCreate,
    db: Session = Depends(get_db),
):
    locker = obter_locker(locker_id, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="Não é possível criar comandos para um armário desativado",
        )

    comando = models.ComandoPendente(
        locker_id=locker_id,
        comando=dados.comando,
        status="PENDENTE",
    )

    db.add(comando)
    db.commit()
    db.refresh(comando)

    return comando


@app.get("/lockers/{locker_id}/comandos")
def listar_comandos(
    locker_id: int,
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    locker = obter_locker(locker_id, db)

    consulta = db.query(
        models.ComandoPendente
    ).filter(
        models.ComandoPendente.locker_id == locker_id
    )

    if status is not None:
        status = status.upper()

        if status not in {"PENDENTE", "EM_EXECUCAO", "EXECUTADO", "FALHA"}:
            raise HTTPException(
                status_code=422,
                detail="Status inválido",
            )

        consulta = consulta.filter(
            models.ComandoPendente.status == status
        )

    return consulta.order_by(
        models.ComandoPendente.id
    ).all()


@app.get("/lockers/{locker_id}/comandos/pendentes")
def buscar_comandos_pendentes(
    locker_id: int,
    db: Session = Depends(get_db),
):
    obter_locker(locker_id, db)

    return db.query(
        models.ComandoPendente
    ).filter(
        models.ComandoPendente.locker_id == locker_id,
        models.ComandoPendente.status == "PENDENTE",
    ).order_by(
        models.ComandoPendente.id
    ).all()


@app.patch("/comandos/{comando_id}/status")
def atualizar_status_comando(
    comando_id: int,
    dados: ComandoStatusUpdate,
    db: Session = Depends(get_db),
):
    comando = db.query(
        models.ComandoPendente
    ).filter(
        models.ComandoPendente.id == comando_id
    ).first()

    if comando is None:
        raise HTTPException(
            status_code=404,
            detail="Comando não encontrado",
        )

    if comando.status != "PENDENTE":
        raise HTTPException(
            status_code=409,
            detail="O comando já foi finalizado",
        )

    if dados.status not in {"EXECUTADO", "FALHA"}:
        raise HTTPException(
            status_code=422,
            detail="O status final deve ser EXECUTADO ou FALHA",
        )

    comando.status = dados.status

    db.commit()
    db.refresh(comando)

    return comando


@app.patch("/comandos/{comando_id}/resolver-manualmente")
def resolver_comando_manualmente(
    comando_id: int,
    dados: ComandoResolucaoManual,
    db: Session = Depends(get_db),
):
    """Resolve um comando interrompido somente após decisão explícita do operador."""
    comando = db.query(
        models.ComandoPendente
    ).filter(
        models.ComandoPendente.id == comando_id
    ).first()

    if comando is None:
        raise HTTPException(
            status_code=404,
            detail="Comando não encontrado",
        )

    if comando.status != "EM_EXECUCAO":
        raise HTTPException(
            status_code=409,
            detail=(
                "A resolução manual só é permitida para comandos em execução. "
                "O comando não será reenviado automaticamente."
            ),
        )

    motivo = dados.motivo.strip()
    if len(motivo) < 5:
        raise HTTPException(
            status_code=422,
            detail="Informe um motivo com pelo menos 5 caracteres",
        )

    comando.status = dados.status
    registrar_log(
        db,
        evento=(
            f"COMANDO_RESOLVIDO_MANUALMENTE "
            f"ID={comando.id} STATUS={dados.status} MOTIVO={motivo}"
        ),
        locker_id=comando.locker_id,
    )

    db.commit()
    db.refresh(comando)

    return {
        "message": "Comando resolvido manualmente",
        "comando_id": comando.id,
        "status": comando.status,
        "motivo": motivo,
    }


# ==================================================
# LEITURAS TEMPORÁRIAS
# ==================================================

@app.post("/leituras-temporarias")
def criar_leitura_temporaria(
    dados: LeituraTemporariaCreate,
    db: Session = Depends(get_db),
):
    locker = obter_locker(dados.locker_id, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="Não é possível criar leituras para um armário desativado",
        )

    uid = dados.uid.strip()
    if not uid:
        raise HTTPException(
            status_code=422,
            detail="UID não pode ser vazio",
        )

    expira_em_local = normalizar_data(dados.expira_em)

    if expira_em_local <= agora_local():
        raise HTTPException(
            status_code=422,
            detail="A expiração deve estar no futuro",
        )

    leitura = models.LeituraTemporaria(
        locker_id=dados.locker_id,
        uid=uid,
        expira_em=data_para_banco(expira_em_local),
        utilizada=False,
    )

    db.add(leitura)
    db.commit()
    db.refresh(leitura)

    return leitura


@app.get("/lockers/{locker_id}/leitura-recente")
def obter_leitura_recente(
    locker_id: int,
    db: Session = Depends(get_db),
):
    locker = obter_locker(locker_id, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="O armário está desativado",
        )

    agora = agora_local().replace(tzinfo=None)

    leitura = db.query(
        models.LeituraTemporaria
    ).filter(
        models.LeituraTemporaria.locker_id == locker_id,
        models.LeituraTemporaria.utilizada.is_(False),
        models.LeituraTemporaria.expira_em > agora,
    ).order_by(
        models.LeituraTemporaria.id.desc()
    ).first()

    if leitura is None:
        return {"leitura_disponivel": False}

    return {
        "leitura_disponivel": True,
        "id": leitura.id,
        "locker_id": leitura.locker_id,
        "uid": leitura.uid,
        "data_criacao": leitura.data_criacao,
        "expira_em": leitura.expira_em,
    }


@app.post("/leituras-temporarias/{leitura_id}/utilizar")
def utilizar_leitura(
    leitura_id: int,
    db: Session = Depends(get_db),
):
    agora = agora_local().replace(tzinfo=None)

    # Atualização condicional: somente uma requisição pode
    # alterar utilizada de False para True enquanto válida.
    linhas_atualizadas = db.query(
        models.LeituraTemporaria
    ).filter(
        models.LeituraTemporaria.id == leitura_id,
        models.LeituraTemporaria.utilizada.is_(False),
        models.LeituraTemporaria.expira_em > agora,
    ).update(
        {models.LeituraTemporaria.utilizada: True},
        synchronize_session=False,
    )

    if linhas_atualizadas == 1:
        db.commit()
        return {"message": "Leitura marcada como utilizada"}

    db.rollback()

    leitura = db.query(
        models.LeituraTemporaria
    ).filter(
        models.LeituraTemporaria.id == leitura_id
    ).first()

    if leitura is None:
        raise HTTPException(
            status_code=404,
            detail="Leitura não encontrada",
        )

    if leitura.utilizada:
        raise HTTPException(
            status_code=409,
            detail="A leitura já foi utilizada",
        )

    raise HTTPException(
        status_code=410,
        detail="A leitura expirou",
    )


# ==================================================
# INTEGRAÇÃO COM ESP32
# ==================================================

def obter_locker_por_mac(mac_address: str, db: Session):
    """Localiza um armário pelo MAC normalizado."""
    mac = mac_address.strip().upper()

    locker = db.query(models.Locker).filter(
        models.Locker.mac_address == mac
    ).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Armário não encontrado para este MAC",
        )

    return locker


@app.post("/esp32/lockers", response_model=Esp32LockerResponse)
def registrar_locker_esp32(
    dados: Esp32LockerCreate,
    x_device_mac: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """
    Registra ou reativa um armário identificado pelo MAC.
    Um registro existente é reutilizado para preservar o histórico.
    """
    mac = dados.mac_address.strip().upper()
    if not x_device_mac or x_device_mac.strip().upper() != mac:
        raise HTTPException(status_code=403, detail="O MAC autenticado não corresponde ao armário informado")

    locker = db.query(models.Locker).filter(
        models.Locker.mac_address == mac
    ).first()

    if locker is None:
        locker = models.Locker(
            mac_address=mac,
            nome=dados.nome.strip(),
            configuracoes=dados.configuracoes,
            ativo=True,
        )
        db.add(locker)
        db.flush()
        registrar_log(
            db,
            evento="ESP32_REGISTRADO",
            locker_id=locker.id,
        )
    else:
        if not locker.ativo:
            raise HTTPException(
                status_code=409,
                detail="Este armário está desativado. A reativação exige uma ação administrativa explícita.",
            )
        locker.nome = dados.nome.strip()
        # Preserva os metadados de autenticação da Dashboard em atualizações do ESP32.
        cfg_atual = dict(locker.configuracoes or {})
        cfg_nova = dict(dados.configuracoes or {})
        if "dashboard_auth" in cfg_atual:
            cfg_nova["dashboard_auth"] = cfg_atual["dashboard_auth"]
        locker.configuracoes = cfg_nova

    db.commit()
    db.refresh(locker)
    return locker


@app.delete("/esp32/lockers/{mac_address}")
def desvincular_locker_esp32(
    mac_address: str,
    db: Session = Depends(get_db),
):
    """
    Desativa o armário sem apagar seu MAC nem seu histórico.
    Uma nova chamada POST com o mesmo MAC poderá reativá-lo.
    """
    locker = obter_locker_por_mac(mac_address, db)

    if locker.ativo:
        locker.ativo = False
        registrar_log(
            db,
            evento="ESP32_DESVINCULADO",
            locker_id=locker.id,
        )
        db.commit()

    return {
        "message": "Armário desvinculado e desativado",
        "locker_id": locker.id,
        "mac_address": locker.mac_address,
        "ativo": locker.ativo,
    }


def _marcar_esp32_online(locker) -> None:
    cfg = dict(locker.configuracoes or {})
    cfg["esp32_last_seen"] = agora_local().isoformat()
    locker.configuracoes = cfg


@app.get("/esp32/lockers/{mac_address}/tags")
def listar_tags_esp32(
    mac_address: str,
    db: Session = Depends(get_db),
):
    """Contrato de sincronização usado pelo firmware: retorna {"tags": [...]}.

    O firmware atual envia Authorization: Bearer e espera uma propriedade tags.
    A sincronização só consulta TAGs ativas permitidas para este armário.
    """
    locker = obter_locker_por_mac(mac_address, db)
    if not locker.ativo:
        raise HTTPException(status_code=409, detail="O armário está desativado")

    permissoes = db.query(models.TagLockerPermission.tag_id).filter(
        models.TagLockerPermission.locker_id == locker.id
    )
    tags = db.query(models.Tag).filter(
        models.Tag.ativa.is_(True),
        (models.Tag.tipo == "ADMIN") | models.Tag.id.in_(permissoes),
    ).order_by(models.Tag.id).all()

    _marcar_esp32_online(locker)
    db.commit()
    return {
        "tags": [
            {"uid": tag.uid, "tipo": tag.tipo, "ativa": tag.ativa}
            for tag in tags
        ]
    }


@app.post("/esp32/lockers/{mac_address}/tags")
def sincronizar_tag_esp32(
    mac_address: str,
    dados: Esp32TagCreate,
    db: Session = Depends(get_db),
):
    """
    Sincroniza uma TAG adicionada localmente ao ESP32.
    TAGs USER recebem permissão para este armário.
    """
    locker = obter_locker_por_mac(mac_address, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="O armário está desativado",
        )

    uid = dados.uid.strip()
    if not uid:
        raise HTTPException(
            status_code=422,
            detail="UID da TAG não pode ser vazio",
        )

    tag = db.query(models.Tag).filter(
        models.Tag.uid == uid
    ).first()

    if tag is None:
        tag = models.Tag(
            uid=uid,
            tipo=dados.tipo,
            ativa=True,
        )
        db.add(tag)
        db.flush()
        registrar_log(
            db,
            evento=(
                "TAG_ADMIN_CADASTRADA"
                if dados.tipo == "ADMIN"
                else "TAG_CADASTRADA"
            ),
            locker_id=locker.id,
            tag_uid=uid,
        )
    else:
        # Não reativar uma TAG globalmente durante a sincronização.
        # A reativação deve ser uma ação administrativa explícita.
        if not tag.ativa:
            raise HTTPException(
                status_code=409,
                detail=(
                    "A TAG está desativada. "
                    "Ela precisa ser reativada por uma ação administrativa "
                    "antes de ser sincronizada."
                ),
            )

        # Não altera silenciosamente o tipo de uma TAG existente.
        if tag.tipo != dados.tipo:
            raise HTTPException(
                status_code=409,
                detail=(
                    "O tipo informado difere do tipo já cadastrado "
                    "para esta TAG."
                ),
            )

    if tag.tipo != "ADMIN":
        permissao = db.query(
            models.TagLockerPermission
        ).filter(
            models.TagLockerPermission.tag_id == tag.id,
            models.TagLockerPermission.locker_id == locker.id,
        ).first()

        if permissao is None:
            db.add(
                models.TagLockerPermission(
                    tag_id=tag.id,
                    locker_id=locker.id,
                )
            )

    db.commit()
    db.refresh(tag)

    return {
        "message": "TAG sincronizada",
        "locker_id": locker.id,
        "mac_address": locker.mac_address,
        "tag": {
            "id": tag.id,
            "uid": tag.uid,
            "tipo": tag.tipo,
            "ativa": tag.ativa,
        },
    }


@app.delete("/esp32/lockers/{mac_address}/tags/{uid}")
def remover_tag_esp32(
    mac_address: str,
    uid: str,
    db: Session = Depends(get_db),
):
    """
    Remove a permissão local dessa TAG neste armário.
    Não desativa globalmente uma TAG que pode ter acesso a outros armários.
    """
    locker = obter_locker_por_mac(mac_address, db)
    tag = db.query(models.Tag).filter(
        models.Tag.uid == uid.strip()
    ).first()

    if tag is None:
        raise HTTPException(
            status_code=404,
            detail="TAG não encontrada",
        )

    if tag.tipo == "ADMIN":
        raise HTTPException(
            status_code=400,
            detail="A remoção de uma TAG ADMIN exige um fluxo administrativo próprio",
        )

    permissao = db.query(
        models.TagLockerPermission
    ).filter(
        models.TagLockerPermission.tag_id == tag.id,
        models.TagLockerPermission.locker_id == locker.id,
    ).first()

    if permissao is not None:
        db.delete(permissao)
        registrar_log(
            db,
            evento="TAG_REMOVIDA_DO_ARMARIO",
            locker_id=locker.id,
            tag_uid=tag.uid,
        )
        db.commit()

    return {
        "message": (
            "Permissão removida"
            if permissao is not None
            else "A TAG já não tinha permissão neste armário"
        ),
        "locker_id": locker.id,
        "tag_uid": tag.uid,
    }


@app.post("/esp32/lockers/{mac_address}/estado")
def atualizar_estado_esp32(
    mac_address: str,
    dados: Esp32LockerState,
    db: Session = Depends(get_db),
):
    """Recebe o estado atual da porta e da trava reportado pelo ESP32."""
    if dados.mac_address.strip().upper() != mac_address.strip().upper():
        raise HTTPException(
            status_code=400,
            detail="O MAC do caminho difere do MAC enviado no corpo",
        )

    locker = obter_locker_por_mac(mac_address, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="O armário está desativado",
        )

    eventos = []

    if locker.porta_fechada != dados.porta_fechada:
        eventos.append(
            "PORTA_FECHADA" if dados.porta_fechada else "PORTA_ABERTA"
        )

    if locker.trava_aberta != dados.trava_aberta:
        eventos.append(
            "TRAVA_ABERTA" if dados.trava_aberta else "TRAVA_FECHADA"
        )

    locker.porta_fechada = dados.porta_fechada
    locker.trava_aberta = dados.trava_aberta
    _marcar_esp32_online(locker)

    for evento in eventos:
        registrar_log(
            db,
            evento=evento,
            locker_id=locker.id,
        )

    db.commit()
    db.refresh(locker)

    return {
        "message": "Estado do armário atualizado",
        "locker": {
            "id": locker.id,
            "mac_address": locker.mac_address,
            "porta_fechada": locker.porta_fechada,
            "trava_aberta": locker.trava_aberta,
        },
    }


@app.get(
    "/esp32/lockers/{mac_address}/comandos",
    response_model=list[Esp32ComandoResponse],
)
def listar_comandos_esp32(
    mac_address: str,
    db: Session = Depends(get_db),
):
    """
    Reserva atomicamente um comando pendente para o ESP32.
    Retorna no máximo um comando novo por consulta.
    """
    locker = obter_locker_por_mac(mac_address, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="O armário está desativado",
        )

    _marcar_esp32_online(locker)
    agora = agora_local()
    pendentes = db.query(
        models.ComandoPendente
    ).filter(
        models.ComandoPendente.locker_id == locker.id,
        models.ComandoPendente.status == "PENDENTE",
    ).order_by(
        models.ComandoPendente.id
    ).all()

    comando = None
    for candidato in pendentes:
        criado_em = normalizar_data(candidato.data_criacao)
        if (agora - criado_em).total_seconds() > TEMPO_MAXIMO_COMANDO_SEGUNDOS:
            candidato.status = "EXPIRADO"
            continue
        comando = candidato
        break

    if comando is None:
        db.commit()
        return []

    # A atualização condicional impede que duas consultas concorrentes
    # reservem o mesmo comando. Comandos antigos não são entregues após timeout.
    linhas_atualizadas = db.query(
        models.ComandoPendente
    ).filter(
        models.ComandoPendente.id == comando.id,
        models.ComandoPendente.locker_id == locker.id,
        models.ComandoPendente.status == "PENDENTE",
    ).update(
        {models.ComandoPendente.status: "EM_EXECUCAO"},
        synchronize_session=False,
    )

    if linhas_atualizadas != 1:
        db.rollback()
        return []

    db.commit()
    db.refresh(comando)
    expira_em = normalizar_data(comando.data_criacao) + timedelta(seconds=TEMPO_MAXIMO_COMANDO_SEGUNDOS)
    return [{
        "id": comando.id,
        "locker_id": comando.locker_id,
        "comando": comando.comando,
        "status": comando.status,
        "data_criacao": comando.data_criacao,
        "expira_em": expira_em,
    }]


@app.patch("/esp32/comandos/{comando_id}/concluido")
def concluir_comando_esp32(
    comando_id: int,
    dados: Esp32ComandoConclusao,
    x_device_mac: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Aceita a conclusão apenas do armário autenticado responsável pelo comando."""
    if not x_device_mac or x_device_mac.strip().upper() != dados.mac_address.strip().upper():
        raise HTTPException(status_code=403, detail="O MAC autenticado não corresponde ao armário informado")
    locker = obter_locker_por_mac(dados.mac_address, db)

    comando = db.query(
        models.ComandoPendente
    ).filter(
        models.ComandoPendente.id == comando_id
    ).first()

    if comando is None:
        raise HTTPException(
            status_code=404,
            detail="Comando não encontrado",
        )

    if comando.locker_id != locker.id:
        raise HTTPException(
            status_code=403,
            detail="Este comando pertence a outro armário",
        )

    if comando.status != "EM_EXECUCAO":
        raise HTTPException(
            status_code=409,
            detail="O comando não está em execução ou já foi finalizado",
        )

    comando.status = dados.status
    db.commit()
    db.refresh(comando)

    return {
        "message": "Resultado do comando registrado",
        "comando_id": comando.id,
        "status": comando.status,
    }


@app.post("/esp32/logs")
def registrar_log_esp32(
    dados: Esp32LogCreate,
    x_device_mac: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Registra evento apenas para o armário autenticado pelo dispositivo."""
    if not x_device_mac or x_device_mac.strip().upper() != dados.mac_address.strip().upper():
        raise HTTPException(status_code=403, detail="O MAC autenticado não corresponde ao armário informado")
    locker = obter_locker_por_mac(dados.mac_address, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="O armário está desativado",
        )

    # Eventos físicos atualizam também o estado atual do armário.
    if dados.evento == "PORTA_ABERTA":
        locker.porta_fechada = False
    elif dados.evento == "PORTA_FECHADA":
        locker.porta_fechada = True
    elif dados.evento == "TRAVA_ABERTA":
        locker.trava_aberta = True
    elif dados.evento == "TRAVA_FECHADA":
        locker.trava_aberta = False

    _marcar_esp32_online(locker)
    log = registrar_log(
        db,
        evento=dados.evento,
        locker_id=locker.id,
        tag_uid=dados.tag_uid,
    )

    db.commit()
    db.refresh(log)

    return {
        "message": "Evento registrado",
        "log_id": log.id,
        "locker_id": locker.id,
        "evento": log.evento,
        "data_hora": log.data_hora,
    }


@app.post("/esp32/lockers/{mac_address}/leitura-temp")
def receber_leitura_temporaria_esp32(
    mac_address: str,
    dados: Esp32LeituraTemporariaCreate,
    db: Session = Depends(get_db),
):
    """
    Recebe o UID lido durante o cadastro remoto.
    A leitura fica disponível por dois minutos para o fluxo de cadastro.
    """
    if dados.mac_address.strip().upper() != mac_address.strip().upper():
        raise HTTPException(
            status_code=400,
            detail="O MAC do caminho difere do MAC enviado no corpo",
        )

    locker = obter_locker_por_mac(mac_address, db)

    if not locker.ativo:
        raise HTTPException(
            status_code=409,
            detail="O armário está desativado",
        )

    uid = dados.uid.strip()
    if not uid:
        raise HTTPException(
            status_code=422,
            detail="UID da TAG não pode ser vazio",
        )

    agora = agora_local()
    leitura = models.LeituraTemporaria(
        locker_id=locker.id,
        uid=uid,
        data_criacao=data_para_banco(agora),
        expira_em=data_para_banco(
            agora + timedelta(minutes=2)
        ),
        utilizada=False,
    )

    db.add(leitura)
    db.commit()
    db.refresh(leitura)

    return {
        "message": "Leitura temporária recebida",
        "id": leitura.id,
        "locker_id": locker.id,
        "uid": leitura.uid,
        "expira_em": leitura.expira_em,
    }



# ==================================================
# ROTAS EXCLUSIVAS DA DASHBOARD (TOKEN + ESCOPO DO ARMARIO)
# ==================================================

class DashboardTagCreate(BaseModel):
    uid: str = Field(min_length=1, max_length=100)


def _locker_dashboard(locker):
    if not locker.ativo:
        raise HTTPException(status_code=409, detail="O armário está desativado")
    return locker


@app.get("/dashboard/tags")
def dashboard_listar_tags(
    locker=Depends(verificar_token_dashboard),
    db: Session = Depends(get_db),
):
    _locker_dashboard(locker)
    permissoes = db.query(models.TagLockerPermission.tag_id).filter(
        models.TagLockerPermission.locker_id == locker.id
    )
    return db.query(models.Tag).filter(
        models.Tag.ativa.is_(True),
        (models.Tag.tipo == "ADMIN") | models.Tag.id.in_(permissoes),
    ).order_by(models.Tag.id).all()


@app.post("/dashboard/tags")
def dashboard_cadastrar_tag(
    dados: DashboardTagCreate,
    locker=Depends(verificar_token_dashboard),
    db: Session = Depends(get_db),
):
    _locker_dashboard(locker)
    uid = dados.uid.strip()
    if not uid:
        raise HTTPException(status_code=422, detail="UID da TAG não pode ser vazio")
    tag = db.query(models.Tag).filter(models.Tag.uid == uid).first()
    if tag is None:
        tag = models.Tag(uid=uid, tipo="USER", ativa=True)
        db.add(tag)
        db.flush()
    elif not tag.ativa:
        tag.ativa = True
        tag.tipo = "USER"
    permissao = db.query(models.TagLockerPermission).filter(
        models.TagLockerPermission.tag_id == tag.id,
        models.TagLockerPermission.locker_id == locker.id,
    ).first()
    if permissao is None:
        db.add(models.TagLockerPermission(tag_id=tag.id, locker_id=locker.id))
    registrar_log(db, evento="TAG_CADASTRADA", locker_id=locker.id, tag_uid=uid)
    db.commit()
    db.refresh(tag)
    return {"message": "TAG autorizada para este armário", "uid": tag.uid, "tipo": tag.tipo, "ativa": tag.ativa, "locker_id": locker.id}


@app.delete("/dashboard/tags/{uid}")
def dashboard_remover_tag(
    uid: str,
    locker=Depends(verificar_token_dashboard),
    db: Session = Depends(get_db),
):
    _locker_dashboard(locker)
    tag = obter_tag(uid, db)
    if tag.tipo == "ADMIN":
        raise HTTPException(status_code=409, detail="TAG ADMIN global não pode ser removida pela Dashboard")
    permissao = db.query(models.TagLockerPermission).filter(
        models.TagLockerPermission.tag_id == tag.id,
        models.TagLockerPermission.locker_id == locker.id,
    ).first()
    if permissao is None:
        raise HTTPException(status_code=404, detail="TAG não autorizada neste armário")
    db.delete(permissao)
    registrar_log(db, evento="TAG_DESATIVADA", locker_id=locker.id, tag_uid=tag.uid)
    db.commit()
    return {"message": "Acesso da TAG removido deste armário", "uid": uid, "locker_id": locker.id}


@app.get("/dashboard/historico")
def dashboard_historico(
    limite: int = Query(default=100, ge=1, le=1000),
    locker=Depends(verificar_token_dashboard),
    db: Session = Depends(get_db),
):
    _locker_dashboard(locker)
    return db.query(models.AccessLog).filter(
        models.AccessLog.locker_id == locker.id
    ).order_by(models.AccessLog.id.desc()).limit(limite).all()


@app.post("/dashboard/abrir")
def dashboard_solicitar_abertura(
    locker=Depends(verificar_token_dashboard),
    db: Session = Depends(get_db),
):
    _locker_dashboard(locker)
    cfg = dict(locker.configuracoes or {})
    ultimo_sinal = cfg.get("esp32_last_seen")
    if not ultimo_sinal:
        raise HTTPException(status_code=409, detail="O ESP32 ainda não confirmou presença recente; abertura remota bloqueada")
    try:
        ultimo_sinal_dt = normalizar_data(datetime.fromisoformat(str(ultimo_sinal)))
    except (TypeError, ValueError):
        raise HTTPException(status_code=409, detail="Não foi possível validar a última comunicação do ESP32")
    if (agora_local() - ultimo_sinal_dt).total_seconds() > TEMPO_MAXIMO_SEM_SINAL_SEGUNDOS:
        raise HTTPException(status_code=409, detail="O ESP32 está sem comunicação recente; abertura remota bloqueada")
    if not locker.porta_fechada:
        raise HTTPException(status_code=409, detail="A porta não está confirmada como fechada")
    if locker.trava_aberta:
        raise HTTPException(status_code=409, detail="A trava já está registrada como aberta")
    comando = models.ComandoPendente(
        locker_id=locker.id,
        comando="ABRIR_PORTA",
        status="PENDENTE",
        data_criacao=data_para_banco(agora_local()),
    )
    db.add(comando)
    db.commit()
    db.refresh(comando)
    return {"message": "Solicitação de abertura criada", "comando_id": comando.id, "locker_id": locker.id, "status": comando.status}
