# app/routers/esp32.py

from datetime import datetime
import re
from typing import Any, Optional, cast

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ..database import get_db
from .. import models, schemas, security

# -----------------------------------------------------------------------------
# INICIALIZAÇÃO DO ROTEADOR DO ESP32
# -----------------------------------------------------------------------------
# Agrupa todas as rotas de integração direta do hardware ESP32 sob o prefixo /esp32.
# A tag "ESP32 - Integração Hardware" separa esses endpoints no Swagger UI.
router = APIRouter(
    prefix="/esp32",
    tags=["ESP32 - Integração Hardware"],
)

security_scheme_esp32 = HTTPBearer(
    auto_error=False,
    description="Cabeçalho opcional no formato 'Bearer <token_esp32>'."
)


# =============================================================================
# FUNCIONALIDADES AUXILIARES E REGRA TRANSVERSAL DE HEARTBEAT
# =============================================================================

def atualizar_heartbeat(locker: models.Locker, db: Session) -> None:
    """
    REGRA TRANSVERSAL (Heartbeat):
    Atualiza automaticamente o carimbo 'ultima_comunicacao' da máquina com o horário
    atual de Brasília em 100% das chamadas HTTP recebidas do ESP32.
    
    Esta função garante que a Dashboard possa calcular o status 'online' do armário.
    """
    # Obtém o momento presente formatado para armazenamento no banco no fuso de Brasília
    agora_br = security.data_para_banco(security.agora_brasilia())
    # Atualiza a coluna do carimbo de presença do armário
    setattr(locker, "ultima_comunicacao", agora_br)
    db.commit()


def obter_armario_autenticado_esp32(
    mac_address: str,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme_esp32),
    db: Session = Depends(get_db),
) -> models.Locker:
    """
    Dependência de autenticação do ESP32.
    
    1. Normaliza e valida o formato do MAC Address recebido no parâmetro de rota.
    2. Localiza o armário cadastrado e marcado como ativo no banco de dados.
    3. Executa a REGRA TRANSVERSAL de Heartbeat (atualiza 'ultima_comunicacao').
    
    Retorno:
        Instância do modelo 'Locker' associado ao MAC Address.
    """
    # Garante a remoção de separadores e padronização do MAC Address em maiúsculas (ex: "AABBCCDDEEFF")
    mac_limpo = schemas.normalizar_mac_address(mac_address)

    # Consulta a base em busca do armário correspondente
    locker = db.query(models.Locker).filter(
        models.Locker.mac_address == mac_limpo,
        models.Locker.ativo.is_(True),
    ).first()

    # Se a máquina não existir ou estiver inativa, rejeita a conexão
    if locker is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Nenhum armário ativo foi localizado com o MAC Address '{mac_limpo}'.",
        )

    # Executa a regra transversal de sinal de vida (Heartbeat) para manter a máquina identificada como 'online'
    atualizar_heartbeat(locker, db)

    return locker


# =============================================================================
# 1. CICLO DE VIDA (PROVISIONAMENTO E RESET)
# =============================================================================

@router.post("/lockers", status_code=status.HTTP_201_CREATED)
def registrar_provisionamento_esp32(
    dados: schemas.Esp32LockerRegisterRequest,
    db: Session = Depends(get_db),
):
    """
    Endpoint de provisionamento inicial enviado pelo ESP32 após encerrar a etapa Bluetooth.
    
    Ações:
    1. Registra ou atualiza o armário na tabela 'locker'.
    2. Registra a TAG Administrador Master na tabela 'tags'.
    3. Gera e armazena o token do ESP32 no JSON 'configuracoes'.
    4. Ativa as flags 'configurado = True', 'ativo = True' e 'receber_comando = True'.
    5. Registra o log de auditoria com evento 'REGISTRO_MAQUINA' e origem 'ESP32'.
    """
    # Extrai o MAC e o UID da TAG Mestre limpos
    mac_limpo = dados.mac_address
    tag_master_hex = dados.tag_master

    # Verifica se já existe um registro correspondente pelo MAC Address ou pelo Nome
    locker = db.query(models.Locker).filter(
        (models.Locker.mac_address == mac_limpo) | (models.Locker.nome == dados.nome.strip())
    ).first()

    # Gera credenciais seguras: Token de acesso do ESP32 e hashes SHA-256
    token_esp32 = security.gerar_token_bearer()
    token_hash = security.gerar_hash_sha256(token_esp32)
    senha_hash = security.gerar_hash_sha256(dados.senha_maquina)

    agora_br = security.data_para_banco(security.agora_brasilia())

    # Caso seja um primeiro cadastro completo do armário no banco
    if locker is None:
        cfg = {
            "dashboard_auth": {"senha_hash": senha_hash},
            "esp32_auth": {"token_hash": token_hash},
        }
        locker = models.Locker(
            mac_address=mac_limpo,
            nome=dados.nome.strip(),
            configuracoes=cfg,
            ativo=True,
            configurado=True,
            porta_fechada=True,
            trava_aberta=False,
            estado_maquina="ESTADO_PADRAO",
            receber_comando=True,
            ultima_comunicacao=agora_br,
        )
        db.add(locker)
        db.flush()
    else:
        # Atualiza as credenciais de um armário reconfigurado
        cfg = cast(dict[str, Any], locker.configuracoes or {})
        cfg["dashboard_auth"] = {"senha_hash": senha_hash}
        cfg["esp32_auth"] = {"token_hash": token_hash}

        setattr(locker, "mac_address", mac_limpo)
        setattr(locker, "nome", dados.nome.strip())
        setattr(locker, "configuracoes", cfg)
        setattr(locker, "ativo", True)
        setattr(locker, "configurado", True)
        setattr(locker, "estado_maquina", "ESTADO_PADRAO")
        setattr(locker, "receber_comando", True)
        setattr(locker, "ultima_comunicacao", agora_br)
        
        # Notifica o SQLAlchemy sobre a alteração da coluna JSON
        flag_modified(locker, "configuracoes") 
        
    # Cadastra a TAG Administrador Mestre na tabela central 'tags'
    tag_admin = db.query(models.Tag).filter(models.Tag.uid == tag_master_hex).first()
    if tag_admin is None:
        tag_admin = models.Tag(uid=tag_master_hex, tipo="ADMIN", ativa=True)
        db.add(tag_admin)
    else:
        setattr(tag_admin, "tipo", "ADMIN")
        setattr(tag_admin, "ativa", True)

    # Registra o evento no histórico de auditoria marcando origem obrigatória 'ESP32'
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        tag_uid=tag_master_hex,
        evento="REGISTRO_MAQUINA",
        origem="ESP32",
        data_hora=agora_br,
    )
    db.add(log_auditoria)
    db.commit()

    # Retorna confirmação de cadastro e o token gerado para uso do dispositivo
    return {
        "status": "sucesso",
        "mensagem": "Armário registrado com sucesso",
        "locker_id": cast(int, locker.id),
        "token_esp32": token_esp32,
    }


@router.delete("/lockers/{mac_address}")
def reset_fabrica_esp32(
    mac_address: str,
    locker: models.Locker = Depends(obter_armario_autenticado_esp32),
    db: Session = Depends(get_db),
):
    """
    Endpoint acionado no reset de fábrica local do ESP32.
    Marca a máquina como 'configurado = False' e 'ativo = False' e gera log 'RESET_FABRICA'.
    """
    # Desativa as flags operacionais e marca o estado como ESTADO_RESET
    setattr(locker, "configurado", False)
    setattr(locker, "ativo", False)
    setattr(locker, "receber_comando", False)
    setattr(locker, "estado_maquina", "ESTADO_RESET")

    # Grava o log de restauração no histórico com origem 'ESP32'
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        evento="RESET_FABRICA",
        origem="ESP32",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    return {
        "status": "sucesso",
        "mensagem": "Armário desvinculado e resetado",
    }


# =============================================================================
# 2. ESTADO FÍSICO E RECEBIMENTO DE COMANDOS
# =============================================================================

@router.post("/lockers/{mac_address}/estado")
def atualizar_estado_esp32(
    mac_address: str,
    dados: schemas.Esp32LockerStateUpdateRequest,
    locker: models.Locker = Depends(obter_armario_autenticado_esp32),
    db: Session = Depends(get_db),
):
    """
    Sincroniza o estado físico dos sensores (porta, trava), a FSM e a flag 'receber_comando' do ESP32.
    
    A definição de 'receber_comando' é fornecida diretamente pelo firmware do ESP32:
    - True: O armário está no modo operacional padrão ou trava aberta e aceita comandos da Dashboard.
    - False: O armário está em modos locais/manuais (ex: Bluetooth, Gerenciar TAG ou Reset) e bloqueia comandos remotos.
    """
    estado_fsm = dados.estado_maquina.strip()

    # Sobrescreve as colunas físicas e lógicas no banco de dados com os valores informados pelo ESP32
    setattr(locker, "porta_fechada", dados.porta_fechada)
    setattr(locker, "trava_aberta", dados.trava_aberta)
    setattr(locker, "estado_maquina", estado_fsm)
    setattr(locker, "receber_comando", dados.receber_comando)

    db.commit()

    return {
        "status": "sucesso",
        "mensagem": "Estado e heartbeat atualizados",
    }


# =============================================================================
# 3. SINCRONIZAÇÃO LOCAL DE TAGS (PUSH VIA BOTÃO FÍSICO)
# =============================================================================

@router.post("/lockers/{mac_address}/tags", status_code=status.HTTP_201_CREATED)
def cadastrar_tag_local_esp32(
    mac_address: str,
    dados: schemas.Esp32TagSyncRequest,
    locker: models.Locker = Depends(obter_armario_autenticado_esp32),
    db: Session = Depends(get_db),
):
    """
    Sincroniza a adição local de uma TAG realizada via botão físico do armário.
    """
    uid_hex = dados.uid_hex

    # Passo 1: Garante que a TAG exista no cadastro central do banco
    tag_obj = db.query(models.Tag).filter(models.Tag.uid == uid_hex).first()
    if tag_obj is None:
        tag_obj = models.Tag(uid=uid_hex, tipo="USER", ativa=True)
        db.add(tag_obj)
        db.flush()
    elif not cast(bool, tag_obj.ativa):
        setattr(tag_obj, "ativa", True)

    # Passo 2: Garante o vínculo de permissão na tabela 'tag_locker_permissions'
    permissao = db.query(models.TagLockerPermission).filter(
        models.TagLockerPermission.tag_id == tag_obj.id,
        models.TagLockerPermission.locker_id == locker.id,
    ).first()

    if permissao is None:
        permissao = models.TagLockerPermission(
            tag_id=cast(int, tag_obj.id),
            locker_id=cast(int, locker.id),
        )
        db.add(permissao)

    # Passo 3: Registra o log histórico da operação com origem 'ESP32'
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        tag_uid=uid_hex,
        evento="INCLUSAO_LOCAL_TAG",
        origem="ESP32",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    return {
        "status": "sucesso",
        "mensagem": "TAG salva no banco central",
        "uid_hex": uid_hex,
    }


@router.delete("/lockers/{mac_address}/tags/{tag_uid}")
def remover_tag_local_esp32(
    mac_address: str,
    tag_uid: str,
    locker: models.Locker = Depends(obter_armario_autenticado_esp32),
    db: Session = Depends(get_db),
):
    """
    Sincroniza a exclusão local de uma TAG realizada via botão físico do armário.
    """
    # Valida e normaliza o UID recebido
    tag_hex = schemas.normalizar_hex_string(tag_uid)
    if not tag_hex:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="UID da TAG inválido.",
        )

    # Localiza a TAG e remove a permissão associada a esta máquina
    tag_obj = db.query(models.Tag).filter(models.Tag.uid == tag_hex).first()
    if tag_obj:
        permissao = db.query(models.TagLockerPermission).filter(
            models.TagLockerPermission.tag_id == tag_obj.id,
            models.TagLockerPermission.locker_id == locker.id,
        ).first()

        if permissao:
            db.delete(permissao)

    # Registra a exclusão local no histórico de auditoria
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        tag_uid=tag_hex,
        evento="EXCLUSAO_LOCAL_TAG",
        origem="ESP32",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    return {
        "status": "sucesso",
        "mensagem": "Permissão da TAG removida do armário",
    }


# =============================================================================
# 4. FILA DE COMANDOS (POLLING E EXECUÇÃO)
# =============================================================================

@router.get("/lockers/{mac_address}/comandos", response_model=list[schemas.Esp32ComandoItemResponse])
def buscar_comandos_pendentes_esp32(
    mac_address: str,
    locker: models.Locker = Depends(obter_armario_autenticado_esp32),
    db: Session = Depends(get_db),
):
    """
    Endpoint de polling do ESP32.
    Busca o comando pendente mais antigo, transiciona seu estado para 'Em Execução' e o devolve.
    """
    # Consulta o comando no estado 'Pendente' mais antigo para este armário (ordem FIFO)
    comando = (
        db.query(models.ComandoPendente)
        .filter(
            models.ComandoPendente.locker_id == locker.id,
            models.ComandoPendente.estado == "Pendente",
        )
        .order_by(models.ComandoPendente.id.asc())
        .first()
    )

    # Se não houver pendências na fila, retorna lista vazia imediatamente
    if comando is None:
        return []

    # Transiciona o estado do comando para 'Em Execução'
    setattr(comando, "estado", "Em Execução")
    db.commit()

    # Retorna o comando envelopado em uma lista
    return [
        schemas.Esp32ComandoItemResponse(
            id=cast(int, comando.id),
            locker_id=cast(int, comando.locker_id),
            comando=cast(str, comando.comando),
            tag_hex=cast(Optional[str], comando.tag_hex),
            estado="Em Execução",
        )
    ]


@router.patch("/comandos/{id}/em-execucao")
def confirmar_comando_em_execucao_esp32(
    id: int,
    dados: schemas.Esp32ComandoEmExecucaoRequest,
    db: Session = Depends(get_db),
):
    """
    Garante a confirmação do estado 'Em Execução' do comando em andamento.
    """
    mac_limpo = dados.mac_address
    locker = db.query(models.Locker).filter(
        models.Locker.mac_address == mac_limpo,
        models.Locker.ativo.is_(True),
    ).first()

    if locker is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Armário não localizado.")

    # Atualiza o heartbeat da máquina
    atualizar_heartbeat(locker, db)

    # Localiza o comando pelo ID
    comando = db.query(models.ComandoPendente).filter(models.ComandoPendente.id == id).first()
    if comando is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comando não encontrado.")

    # Sincroniza o estado em execução
    setattr(comando, "estado", "Em Execução")
    db.commit()

    return {
        "status": "sucesso",
        "mensagem": "Comando confirmado em execução",
    }


# Padrão de códigos de falha enviados pelo firmware em 'mensagem_retorno' (ex: 'FALHA_INCLUSAO_MEMORIA_CHEIA')
PADRAO_CODIGO_FALHA = re.compile(r"^FALHA_[A-Z0-9_]+$")


def aplicar_permissoes_do_comando(db: Session, locker: models.Locker, tipo_cmd: str, tag_hex: Optional[str]) -> None:
    """
    Reflete no banco central o efeito de um comando de TAG concluído com sucesso no ESP32.

    Executado no momento em que o ESP32 reporta a conclusão (e não quando a Dashboard consulta
    o status), para que a permissão seja gravada mesmo que a Dashboard pare de acompanhar o comando.
    """
    if not tag_hex:
        return

    if tipo_cmd in ("ADICIONAR_TAG", "LER_NOVA_TAG"):
        tag_obj = db.query(models.Tag).filter(models.Tag.uid == tag_hex).first()
        if tag_obj is None:
            tag_obj = models.Tag(uid=tag_hex, tipo="USER", ativa=True)
            db.add(tag_obj)
            db.flush()
        elif not cast(bool, tag_obj.ativa):
            setattr(tag_obj, "ativa", True)

        if cast(str, tag_obj.tipo) != "ADMIN":
            permissao = db.query(models.TagLockerPermission).filter(
                models.TagLockerPermission.tag_id == tag_obj.id,
                models.TagLockerPermission.locker_id == locker.id,
            ).first()
            if permissao is None:
                db.add(models.TagLockerPermission(tag_id=cast(int, tag_obj.id), locker_id=cast(int, locker.id)))

    elif tipo_cmd == "REMOVER_TAG":
        tag_obj = db.query(models.Tag).filter(models.Tag.uid == tag_hex).first()
        if tag_obj:
            permissao = db.query(models.TagLockerPermission).filter(
                models.TagLockerPermission.tag_id == tag_obj.id,
                models.TagLockerPermission.locker_id == locker.id,
            ).first()
            if permissao:
                db.delete(permissao)


@router.patch("/comandos/{id}/concluido")
def concluir_comando_esp32(
    id: int,
    dados: schemas.Esp32ComandoConcluidoRequest,
    db: Session = Depends(get_db),
):
    """
    Reporta o resultado final da execução de um comando pelo ESP32.
    
    Ações:
    1. Grava 'estado = Executado', 'status_execucao' e 'mensagem_retorno'.
    2. Se 'LER_NOVA_TAG' com sucesso, salva a 'tag_hex' capturada diretamente no comando.
    3. Executa as atualizações de permissões e estado da trava no banco.
    4. Gera o log histórico com 'origem = ESP32'.
    """
    mac_limpo = dados.mac_address
    locker = db.query(models.Locker).filter(
        models.Locker.mac_address == mac_limpo,
        models.Locker.ativo.is_(True),
    ).first()

    if locker is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Armário não localizado.")

    # Executa o heartbeat transversal de sinal de vida
    atualizar_heartbeat(locker, db)

    # Localiza a pendência do comando
    comando = db.query(models.ComandoPendente).filter(models.ComandoPendente.id == id).first()
    if comando is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comando não encontrado.")

    # Impede que um armário conclua comandos de outro armário
    if cast(int, comando.locker_id) != cast(int, locker.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Este comando pertence a outro armário.")

    status_res = dados.status_execucao
    # Se a requisição trouxe um UID de TAG (ex: no comando LER_NOVA_TAG), utiliza-o; do contrário usa o do comando
    tag_hex = dados.tag_hex or cast(Optional[str], comando.tag_hex)
    tipo_cmd = cast(str, comando.comando)

    # Grava o encerramento do comando na fila
    setattr(comando, "estado", "Executado")
    setattr(comando, "status_execucao", status_res)
    setattr(comando, "tag_hex", tag_hex)
    setattr(comando, "mensagem_retorno", dados.mensagem_retorno or f"Comando {tipo_cmd} finalizado com {status_res}.")

    # Lógica de atualização do banco de dados e seleção da chave de log por tipo de comando
    evento_log = f"COMANDO_{tipo_cmd}_{status_res.upper()}"

    if tipo_cmd == "ABRIR_PORTA":
        if status_res == "sucesso":
            # Se a trava foi aberta com sucesso, atualiza o indicador mecânico no banco
            setattr(locker, "trava_aberta", True)
            evento_log = "COMANDO_ABRIR_PORTA_SUCESSO"
        else:
            evento_log = "FALHA_SOLENOIDE_HARDWARE"

    elif tipo_cmd == "LER_NOVA_TAG":
        if status_res == "sucesso":
            evento_log = "COMANDO_LER_NOVA_TAG_SUCESSO"
        else:
            evento_log = "FALHA_LEITOR_RFID_TIMEOUT"

    elif tipo_cmd == "ADICIONAR_TAG":
        if status_res == "sucesso":
            evento_log = "COMANDO_ADCIONAR_TAG_SUCESSO"
        else:
            evento_log = "FALHA_INCLUSAO_MEMORIA_CHEIA"

    elif tipo_cmd == "REMOVER_TAG":
        if status_res == "sucesso":
            evento_log = "COMANDO_REMOVER_TAG_SUCESSO"
        else:
            evento_log = "FALHA_REMOVER_TAG"

    # Em caso de falha, se o firmware informou um código específico (ex: 'FALHA_TAG_ADMIN_NAO_PERMITIDA'),
    # ele descreve melhor o motivo do que o código genérico escolhido acima
    if status_res == "falha" and dados.mensagem_retorno and PADRAO_CODIGO_FALHA.match(dados.mensagem_retorno.strip()):
        evento_log = dados.mensagem_retorno.strip()

    # Grava/remove a permissão da TAG no banco central já na conclusão do comando
    if status_res == "sucesso":
        aplicar_permissoes_do_comando(db, locker, tipo_cmd, tag_hex)

    # Registra o evento no histórico de auditoria com origem obrigatória 'ESP32'
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        tag_uid=tag_hex,
        evento=evento_log,
        origem="ESP32",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    return {
        "status": "sucesso",
        "mensagem": "Conclusão do comando registrada com sucesso",
    }


# =============================================================================
# 5. REGISTRO DE EVENTOS E ACESSOS PRESENCIAIS
# =============================================================================

@router.post("/logs", status_code=status.HTTP_201_CREATED)
def receber_log_presencial_esp32(
    dados: schemas.Esp32LogPushRequest,
    db: Session = Depends(get_db),
):
    """
    Recebe eventos operacionais e de acesso gerados presencialmente no armário.
    Garante que o campo 'origem' seja obrigatoriamente registrado como 'ESP32'.
    """
    mac_limpo = dados.mac_address
    locker = db.query(models.Locker).filter(
        models.Locker.mac_address == mac_limpo,
        models.Locker.ativo.is_(True),
    ).first()

    if locker is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Armário ativo com MAC Address '{mac_limpo}' não encontrado.",
        )

    # Executa o heartbeat transversal
    atualizar_heartbeat(locker, db)

    # Cria a entrada no histórico de acesso fixando a origem em 'ESP32'
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        tag_uid=dados.tag_hex,
        evento=dados.evento.strip(),
        origem="ESP32",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    return {
        "status": "sucesso",
        "mensagem": "Evento registrado com sucesso",
    }