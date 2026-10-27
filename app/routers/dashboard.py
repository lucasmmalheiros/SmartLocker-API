# app/routers/dashboard.py

from datetime import datetime
from typing import Any, Optional, cast

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ..database import get_db
from .. import models, schemas, security


# -----------------------------------------------------------------------------
# INICIALIZAÇÃO DO ROTEADOR DA DASHBOARD
# -----------------------------------------------------------------------------
# Agrupa todas as rotas de gerenciamento web sob o prefixo /dashboard.
# A tag "Dashboard - Gestão Web" organiza a documentação interativa do Swagger.
router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard - Gestão Web"],
)

# Esquema de autenticação Bearer nativo do FastAPI para integração perfeita com o Swagger UI (OpenAPI).
security_scheme = HTTPBearer(
    auto_error=False,
    description="Insira apenas a chave do Token Bearer obtida na rota 'POST /dashboard/lockers'."
)


# =============================================================================
# FUNCIONALIDADES AUXILIARES E DEPENDÊNCIAS DE SEGURANÇA
# =============================================================================

def obter_armario_autenticado_dashboard(
    id: Optional[int] = None,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> models.Locker:
    """
    Função de dependência do FastAPI responsável por validar o Token Bearer da Dashboard.
    
    Passos de Execução:
    1. Verifica a presença das credenciais Bearer fornecidas no cabeçalho HTTP.
    2. Extrai o token em texto plano e calcula seu hash SHA-256.
    3. Percorre os armários ativos no banco de dados para localizar aquele cujo
       'token_hash' armazenado na coluna 'configuracoes' seja idêntico ao hash enviado.
    4. Caso um 'id' tenha sido passado na rota, valida se o token pertence exatamente a ele.
    
    Retorno:
        Instância do modelo 'Locker' autenticado.
        
    Exceções:
        401 Unauthorized: Token ausente, formato inválido, expirado ou revogado.
        403 Forbidden: O token é válido, mas pertence a outro armário.
    """
    # Passo 1: Valida se o cabeçalho Authorization foi enviado e se possui credenciais no esquema Bearer
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cabeçalho Authorization: Bearer <token> é obrigatório.",
        )

    # Extrai a string pura do token (o HTTPBearer já remove a palavra 'Bearer ' automaticamente)
    token_plano = credentials.credentials.strip()
    if not token_plano:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acesso ausente no cabeçalho.",
        )

    # Passo 2: Gera o hash SHA-256 do token recebido para comparar com o hash salvo no banco
    hash_recebido = security.gerar_hash_sha256(token_plano)

    # Passo 3: Busca todos os armários marcados como ativos no banco de dados
    armarios_ativos = db.query(models.Locker).filter(models.Locker.ativo.is_(True)).all()
    armario_encontrado = None

    # Percorre os armários e inspeciona o dicionário JSON de configurações em busca do token de sessão ativo
    for armario in armarios_ativos:
        # Garante a conversão do campo JSON 'configuracoes' para um dicionário Python
        cfg = cast(dict[str, Any], armario.configuracoes or {})
        # Obtém o bloco 'dashboard_auth' contendo os hashes de autenticação da Web
        auth_info = cast(dict[str, Any], cfg.get("dashboard_auth", {}))
        hash_salvo = auth_info.get("token_hash")

        # Compara o hash em tempo constante para mitigar ataques de timing
        if hash_salvo and security.comparar_tokens(str(hash_salvo), hash_recebido):
            armario_encontrado = armario
            break

    # Se nenhum armário correspondeu ao token recebido, rejeita a requisição
    if armario_encontrado is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de sessão inválido, expirado ou revogado.",
        )

    # Passo 4: Se a rota especificar um id no Path, garante que o token pertence a esta máquina especificamente
    if id is not None and cast(int, armario_encontrado.id) != id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem permissão para acessar as informações deste armário.",
        )

    # Retorna o modelo SQLAlchemy do armário autenticado para ser injetado na rota chamadora
    return armario_encontrado


def validar_pre_requisitos_operacionais(locker: models.Locker) -> None:
    """
    Valida os 3 pilares de prontidão operacional antes de autorizar comandos remotos da Dashboard:
    
    1. 'configurado == True': O ESP32 deve ter encerrado a etapa de fábrica via Bluetooth.
    2. 'online == True': O carimbo 'ultima_comunicacao' deve estar dentro do limite de 90 segundos.
    3. 'receber_comando == True': A FSM do ESP32 deve estar em modo padrão ou trava aberta.
       Modos manuais/locais (Bluetooth, Cadastro de TAG ou Reset) bloqueiam novos comandos.
       
    Exceção:
        409 Conflict: Lançada caso qualquer uma das condições não seja satisfeita.
    """
    # Pilar 1: Verificação de conclusão do setup de fábrica no ESP32
    if not cast(bool, locker.configurado):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este armário ainda não concluiu a configuração inicial via Bluetooth no ESP32.",
        )

    # Pilar 2: Verificação do Heartbeat de conectividade (presença do carimbo de data/hora)
    if locker.ultima_comunicacao is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Armário está Offline. Nenhum sinal de comunicação registrado do ESP32.",
        )

    # Calcula a diferença de tempo entre o instante atual (horário de Brasília) e o último heartbeat
    agora = security.agora_brasilia()
    ultima_comm_norm = security.normalizar_data(cast(datetime, locker.ultima_comunicacao))
    diferenca_segundos = (agora - ultima_comm_norm).total_seconds()

    # Bloqueia a operação se o ESP32 não enviou requisições nos últimos 90 segundos
    if diferenca_segundos > 90:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Armário está Offline. Sem sinal do ESP32 nos últimos 90 segundos.",
        )

    # Pilar 3: Verificação da flag 'receber_comando' (mantida dinamicamente pelo estado da FSM do ESP32)
    if not cast(bool, locker.receber_comando):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"O armário está no modo {locker.estado_maquina} e não pode receber comandos da Dashboard.",
        )


# =============================================================================
# ROTAS DE AUTENTICAÇÃO E SESSÃO
# =============================================================================

@router.post("/lockers", response_model=schemas.DashboardAuthResponse)
def autenticar_dashboard(
    dados: schemas.DashboardAuthRequest,
    db: Session = Depends(get_db),
):
    """
    Realiza o login e vínculo da Dashboard a um armário cadastrado.
    
    Fluxo de Processamento:
    1. Localiza o armário pelo seu 'nome' único no banco.
    2. Garante que o armário tenha finalizado a etapa de setup inicial ('configurado == True').
    3. Compara o hash SHA-256 da 'senha_maquina' enviada com o hash registrado no JSON 'configuracoes'.
    4. Gera um token Bearer seguro de 32 bytes, armazena seu hash SHA-256 na sessão e gera um log com origem 'DASHBOARD'.
    """
    # Busca o armário na base de dados utilizando o nome fornecido no corpo da requisição
    locker = db.query(models.Locker).filter(models.Locker.nome == dados.nome.strip()).first()
    if locker is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhum armário encontrado com este nome.",
        )

    # Verifica se o armário já concluiu o procedimento de provisionamento via Bluetooth
    if not cast(bool, locker.configurado):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este armário ainda não concluiu a configuração inicial no ESP32.",
        )

    # Recupera o dicionário 'configuracoes' onde ficam guardados os hashes das senhas e tokens
    cfg = cast(dict[str, Any], locker.configuracoes or {})
    auth_info = cast(dict[str, Any], cfg.get("dashboard_auth", {}))
    senha_hash_salvo = auth_info.get("senha_hash")

    # Calcula o hash da senha recebida e compara de forma segura com o hash armazenado
    if not senha_hash_salvo or not security.comparar_tokens(
        str(senha_hash_salvo), security.gerar_hash_sha256(dados.senha_maquina)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Senha da máquina incorreta.",
        )

    # Gera um novo token Bearer aleatório de 32 bytes para representar a sessão da Dashboard
    nuevo_token = security.gerar_token_bearer()
    # Atualiza o hash SHA-256 do token recém-criado nas configurações do armário
    auth_info["token_hash"] = security.gerar_hash_sha256(nuevo_token)
    cfg["dashboard_auth"] = auth_info
    setattr(locker, "configuracoes", cfg)
    
    # Notifica o SQLAlchemy de que a coluna JSON 'configuracoes' foi alterada
    flag_modified(locker, "configuracoes")  

    # Registra o evento de login no histórico de auditoria
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        evento="DASHBOARD_AUTENTICADA",
        origem="DASHBOARD",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()
    
    # Busca a TAG Administrador Mestre cadastrada no sistema para incluir na resposta
    tag_master = db.query(models.Tag).filter(models.Tag.tipo == "ADMIN").first()
    tag_mestre_uid = cast(str, tag_master.uid) if tag_master else None

    # Devolve a estrutura de resposta formatada conforme o schema Pydantic DashboardAuthResponse
    return schemas.DashboardAuthResponse(
        token=nuevo_token,
        tipo_token="bearer",
        maquina_id=cast(int, locker.id),
        identificador=cast(str, locker.identificador),
        nome=cast(str, locker.nome),
        tag_mestre=tag_mestre_uid,
        configurado=cast(bool, locker.configurado),
        estado_maquina=cast(str, locker.estado_maquina),
        receber_comando=cast(bool, locker.receber_comando),
    )


# =============================================================================
# DIAGNÓSTICO E MONITORAMENTO EM TEMPO REAL
# =============================================================================

@router.get("/lockers/{id}/estado", response_model=schemas.DashboardLockerEstadoResponse)
def consultar_estado_armario(
    id: int,
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
):
    """
    Retorna o diagnóstico em tempo real do estado físico, FSM e conectividade do armário.
    Calcula dinamicamente a flag 'online' baseando-se no limite de 90s do carimbo 'ultima_comunicacao'.
    """
    agora = security.agora_brasilia()
    esta_online = False
    data_comm_fmt = None

    # Se houver registro prévio de comunicação, avalia o limiar de tempo para determinar o status Online
    if locker.ultima_comunicacao is not None:
        comm_norm = security.normalizar_data(cast(datetime, locker.ultima_comunicacao))
        # Considera online apenas se a última requisição do ESP32 foi registrada nos últimos 90 segundos
        esta_online = (agora - comm_norm).total_seconds() <= 90
        # Formata a data e hora para exibição amigável no padrão brasileiro (DD/MM/AAAA HH:MM:SS)
        data_comm_fmt = security.formatar_data_br(cast(datetime, locker.ultima_comunicacao))

    # Monta a resposta com o diagnóstico completo do hardware e da FSM
    return schemas.DashboardLockerEstadoResponse(
        maquina_id=cast(int, locker.id),
        nome=cast(str, locker.nome),
        online=esta_online,
        ultima_comunicacao=data_comm_fmt,
        configurado=cast(bool, locker.configurado),
        porta_fechada=cast(bool, locker.porta_fechada),
        trava_aberta=cast(bool, locker.trava_aberta),
        estado_maquina=cast(str, locker.estado_maquina),
        receber_comando=cast(bool, locker.receber_comando),
    )


# =============================================================================
# HISTÓRICO DE ACESSOS E POLLING DELTA
# =============================================================================

@router.get("/lockers/{id}/logs", response_model=schemas.DashboardLogsListResponse)
def consultar_historico_logs(
    id: int,
    limite: int = Query(default=100, ge=1, le=1000, description="Quantidade máxima de registros a retornar."),
    ultimo_log_id: Optional[int] = Query(default=None, description="ID do último log lido para polling delta."),
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
    db: Session = Depends(get_db),
):
    """
    Consulta o histórico de auditoria do armário com suporte a polling delta.
    
    Se 'ultimo_log_id' for informado e corresponder ao maior ID no banco,
    retorna 'houve_alteracao = False' e economiza tráfego de dados na rede.
    """
    # Consulta a base de dados para obter o ID do log mais recente registrado para este armário
    log_mais_recente = (
        db.query(models.AccessLog)
        .filter(models.AccessLog.locker_id == locker.id)
        .order_by(models.AccessLog.id.desc())
        .first()
    )

    # Identifica o maior ID atualmente existente no histórico
    maior_id_atual = cast(int, log_mais_recente.id) if log_mais_recente else None

    # LÓGICA DE POLLING DELTA: Se a Dashboard já possui o log mais recente, responde imediatamente sem reenviar dados
    if ultimo_log_id is not None and maior_id_atual == ultimo_log_id:
        return schemas.DashboardLogsListResponse(
            houve_alteracao=False,
            ultimo_log_id=ultimo_log_id,
            logs=[],
        )

    # Caso contrário, realiza a busca dos registros de histórico respeitando o limite definido
    logs_db = (
        db.query(models.AccessLog)
        .filter(models.AccessLog.locker_id == locker.id)
        .order_by(models.AccessLog.id.desc())
        .limit(limite)
        .all()
    )

    # Converte os modelos SQLAlchemy para a estrutura Pydantic de resposta, formatando as datas para o padrão BR
    logs_formatados = [
        schemas.DashboardLogItemResponse(
            id=cast(int, l.id),
            evento=cast(str, l.evento),
            tag_hex=cast(Optional[str], l.tag_uid),
            data_hora=security.formatar_data_br(cast(Optional[datetime], l.data_hora)) or "",
            origem=cast(str, l.origem),
        )
        for l in logs_db
    ]

    # Retorna o envelope contendo a flag de alteração e a lista atualizada de eventos
    return schemas.DashboardLogsListResponse(
        houve_alteracao=True,
        ultimo_log_id=maior_id_atual,
        logs=logs_formatados,
    )


# =============================================================================
# GERENCIAMENTO DE TAGS PELA DASHBOARD
# =============================================================================

@router.get("/lockers/{id}/tags", response_model=list[schemas.DashboardTagItemResponse])
def listar_tags_autorizadas(
    id: int,
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
    db: Session = Depends(get_db),
):
    """
    Lista todas as TAGs ativas autorizadas a abrir o armário (incluindo a TAG Master ADMIN).
    """
    # Subconsulta para obter os IDs das TAGs vinculadas a este armário na tabela de permissões
    permissoes_ids = db.query(models.TagLockerPermission.tag_id).filter(
        models.TagLockerPermission.locker_id == locker.id
    )

    # Busca as TAGs ativas que pertençam ao grupo ADMIN ou que possuam permissão expressa de acesso
    tags_db = (
        db.query(models.Tag)
        .filter(
            models.Tag.ativa.is_(True),
            (models.Tag.tipo == "ADMIN") | models.Tag.id.in_(permissoes_ids),
        )
        .order_by(models.Tag.id)
        .all()
    )

    # Formata a lista de TAGs autorizadas para retorno à Dashboard
    return [
        schemas.DashboardTagItemResponse(
            id=cast(int, t.id),
            tag_hex=cast(str, t.uid),
            tipo=cast(Any, t.tipo),
            ativa=cast(bool, t.ativa),
        )
        for t in tags_db
    ]


@router.post("/lockers/{id}/tags", response_model=schemas.DashboardComandoEnfileiradoResponse)
def enfileirar_adicao_manual_tag(
    id: int,
    dados: schemas.DashboardAddTagRequest,
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
    db: Session = Depends(get_db),
):
    """
    Enfileira o comando 'ADICIONAR_TAG' para inserção manual de uma TAG enviada pela Dashboard (ex: NFC do mobile).
    """
    # Passo 1: Executa a validação rigorosa dos três pilares operacionais (setup, conectividade online e FSM)
    validar_pre_requisitos_operacionais(locker)

    tag_hex = dados.tag_hex

    # Passo 2: Checa se a TAG especificada já se encontra cadastrada e ativa para esta mesma máquina
    tag_existente = db.query(models.Tag).filter(models.Tag.uid == tag_hex).first()
    if tag_existente and cast(bool, tag_existente.ativa):
        permissao = db.query(models.TagLockerPermission).filter(
            models.TagLockerPermission.tag_id == tag_existente.id,
            models.TagLockerPermission.locker_id == locker.id,
        ).first()
        # Se o vínculo de permissão já existe ou se é uma TAG Mestre, rejeita com erro HTTP 409
        if permissao or cast(str, tag_existente.tipo) == "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A TAG '{tag_hex}' já possui permissão de acesso para este armário.",
            )

    # Passo 3: Cria a entrada do comando assíncrono na tabela 'comandos_pendentes'
    comando = models.ComandoPendente(
        locker_id=cast(int, locker.id),
        comando="ADICIONAR_TAG",
        tag_hex=tag_hex,
        estado="Pendente",
        data_criacao=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(comando)
    db.flush()  # Executa o flush para que o ID do comando seja gerado pelo banco antes do commit

    # Passo 4: Grava o log de intenção de adição no histórico com origem 'DASHBOARD'
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        tag_uid=tag_hex,
        evento="SOLICITACAO_ADICIONAR_TAG",
        origem="DASHBOARD",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    # Retorna o ID do comando enfileirado para que a Dashboard possa iniciar o polling de acompanhamento
    return schemas.DashboardComandoEnfileiradoResponse(
        message="Comando ADICIONAR_TAG enviado para a fila",
        comando_id=cast(int, comando.id),
        comando="ADICIONAR_TAG",
        tag_hex=tag_hex,
        estado="Pendente",
        status_execucao=None,
    )


@router.delete("/lockers/{id}/tags/{uid}", response_model=schemas.DashboardComandoEnfileiradoResponse)
def enfileirar_remocao_tag(
    id: int,
    uid: str,
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
    db: Session = Depends(get_db),
):
    """
    Enfileira o comando 'REMOVER_TAG' para revogar a permissão de uma TAG do armário.
    """
    # Valida pré-requisitos operacionais do armário
    validar_pre_requisitos_operacionais(locker)

    # Normaliza o UID recebido via URL para formato Hexadecimal maiúsculo
    tag_hex = schemas.normalizar_hex_string(uid)
    if not tag_hex:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="UID da TAG inválido.",
        )

    # Garante que ninguém consiga revogar o acesso da TAG Administrador Mestre via Dashboard
    tag_existente = db.query(models.Tag).filter(models.Tag.uid == tag_hex).first()
    if tag_existente and cast(str, tag_existente.tipo) == "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A TAG Administrador não pode ser removida via Dashboard.",
        )

    # Enfileira o comando REMOVER_TAG na tabela de pendências
    comando = models.ComandoPendente(
        locker_id=cast(int, locker.id),
        comando="REMOVER_TAG",
        tag_hex=tag_hex,
        estado="Pendente",
        data_criacao=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(comando)
    db.flush()

    # Registra o evento de solicitação no log de auditoria com origem 'DASHBOARD'
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        tag_uid=tag_hex,
        evento="SOLICITACAO_REMOVER_TAG",
        origem="DASHBOARD",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    # Devolve a confirmação de enfileiramento com o ID para polling
    return schemas.DashboardComandoEnfileiradoResponse(
        message="Comando REMOVER_TAG enviado para a fila",
        comando_id=cast(int, comando.id),
        comando="REMOVER_TAG",
        tag_hex=tag_hex,
        estado="Pendente",
        status_execucao=None,
    )


# =============================================================================
# COMANDOS DE HARDWARE (LEITURA REMOTA E ABERTURA)
# =============================================================================

@router.post("/lockers/{id}/comandos/ler-tag", response_model=schemas.DashboardComandoEnfileiradoResponse)
def enfileirar_leitura_remota(
    id: int,
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
    db: Session = Depends(get_db),
):
    """
    Enfileira o comando 'LER_NOVA_TAG' para colocar o armário em modo de captura de um cartão no leitor MFRC522.
    """
    # Valida pré-requisitos de conectividade e estado da FSM
    validar_pre_requisitos_operacionais(locker)

    # Insere o comando na fila sem especificar UID de TAG (pois a TAG será descoberta durante a leitura física)
    comando = models.ComandoPendente(
        locker_id=cast(int, locker.id),
        comando="LER_NOVA_TAG",
        tag_hex=None,
        estado="Pendente",
        data_criacao=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(comando)
    db.flush()

    # Grava o evento de auditoria no histórico
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        evento="SOLICITACAO_LEITURA_REMONTA_TAG",
        origem="DASHBOARD",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    return schemas.DashboardComandoEnfileiradoResponse(
        message="Comando LER_NOVA_TAG enviado para a fila",
        comando_id=cast(int, comando.id),
        comando="LER_NOVA_TAG",
        tag_hex=None,
        estado="Pendente",
        status_execucao=None,
    )


@router.post("/lockers/{id}/comandos/abrir", response_model=schemas.DashboardComandoEnfileiradoResponse)
def enfileirar_abertura_remota(
    id: int,
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
    db: Session = Depends(get_db),
):
    """
    Enfileira a solicitação 'ABRIR_PORTA' para acionamento remoto do solenoide da trava.
    
    Validações Mecânicas adicionais:
    - A porta deve estar fisicamente fechada ('porta_fechada == True').
    - A trava não pode já estar na posição aberta ('trava_aberta == False').
    """
    # Valida pré-requisitos operacionais básicos
    validar_pre_requisitos_operacionais(locker)

    # Validação de integridade física: Impede enfileirar comando se a porta já estiver aberta no sensor
    if not cast(bool, locker.porta_fechada):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A porta do armário já está aberta.",
        )

    # Impede reenviar comando se a trava física já se encontra recuada/aberta
    if cast(bool, locker.trava_aberta):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A trava do armário já está aberta.",
        )

    # Cria a pendência do comando ABRIR_PORTA
    comando = models.ComandoPendente(
        locker_id=cast(int, locker.id),
        comando="ABRIR_PORTA",
        tag_hex=None,
        estado="Pendente",
        data_criacao=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(comando)
    db.flush()

    # Registra o log de intenção de abertura remota
    log_auditoria = models.AccessLog(
        locker_id=cast(int, locker.id),
        evento="SOLICITACAO_ABERTURA_REMOTA",
        origem="DASHBOARD",
        data_hora=security.data_para_banco(security.agora_brasilia()),
    )
    db.add(log_auditoria)
    db.commit()

    return schemas.DashboardComandoEnfileiradoResponse(
        message="Comando ABRIR_PORTA enviado para a fila",
        comando_id=cast(int, comando.id),
        comando="ABRIR_PORTA",
        tag_hex=None,
        estado="Pendente",
        status_execucao=None,
    )


# =============================================================================
# POLLING DE RESOLUÇÃO DE COMANDOS (`GET /dashboard/comandos/{comando_id}`)
# =============================================================================

@router.get("/comandos/{comando_id}", response_model=schemas.DashboardComandoStatusResponse)
def consultar_status_comando(
    comando_id: int,
    locker: models.Locker = Depends(obter_armario_autenticado_dashboard),
    db: Session = Depends(get_db),
):
    """
    Realiza o polling do progresso e resultado final de um comando enfileirado.
    
    Regras de Negócio de Sincronização ao Concluir com 'sucesso':
    - 'ADICIONAR_TAG' / 'LER_NOVA_TAG': Garante a inserção/reativação da TAG e o vínculo em 'tag_locker_permissions'.
    - 'REMOVER_TAG': Revoga a permissão da TAG em 'tag_locker_permissions'.
    """
    # Busca o comando pelo ID fornecido
    comando = db.query(models.ComandoPendente).filter(models.ComandoPendente.id == comando_id).first()
    if comando is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comando não encontrado.",
        )

    # Garante segurança estrita de isolamento: O comando deve obrigatoriamente pertencer ao armário autenticado
    if cast(int, comando.locker_id) != cast(int, locker.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Este comando pertence a outro armário.",
        )

    # Caso o comando ainda esteja em fila ou em processamento no hardware do ESP32
    if cast(str, comando.estado) in ("Pendente", "Em Execução"):
        return schemas.DashboardComandoStatusResponse(
            comando_id=cast(int, comando.id),
            comando=cast(str, comando.comando),
            estado=cast(Any, comando.estado),
            status_execucao=cast(Any, comando.status_execucao),
            tag_hex=cast(Optional[str], comando.tag_hex),
            mensagem=cast(Optional[str], comando.mensagem_retorno) or "Comando em fila/processamento no ESP32.",
        )

    # Caso o comando já tenha sido finalizado pelo ESP32 com resultado de 'sucesso'
    if cast(str, comando.estado) == "Executado" and cast(str, comando.status_execucao) == "sucesso":
        tag_hex = cast(Optional[str], comando.tag_hex)

        # Trata comandos que cadastram ou capturam novas TAGs
        if cast(str, comando.comando) in ("ADICIONAR_TAG", "LER_NOVA_TAG") and tag_hex:
            # Cadastra a TAG na tabela central caso ainda não exista
            tag_obj = db.query(models.Tag).filter(models.Tag.uid == tag_hex).first()
            if tag_obj is None:
                tag_obj = models.Tag(uid=tag_hex, tipo="USER", ativa=True)
                db.add(tag_obj)
                db.flush()
            elif not cast(bool, tag_obj.ativa):
                setattr(tag_obj, "ativa", True)

            # Garante a inserção do vínculo de permissão na tabela 'tag_locker_permissions'
            if cast(str, tag_obj.tipo) != "ADMIN":
                permissao = db.query(models.TagLockerPermission).filter(
                    models.TagLockerPermission.tag_id == tag_obj.id,
                    models.TagLockerPermission.locker_id == locker.id,
                ).first()
                if permissao is None:
                    db.add(models.TagLockerPermission(tag_id=cast(int, tag_obj.id), locker_id=cast(int, locker.id)))
            db.commit()

        # Trata comandos que removem/revogam permissões de TAGs
        elif cast(str, comando.comando) == "REMOVER_TAG" and tag_hex:
            tag_obj = db.query(models.Tag).filter(models.Tag.uid == tag_hex).first()
            if tag_obj:
                permissao = db.query(models.TagLockerPermission).filter(
                    models.TagLockerPermission.tag_id == tag_obj.id,
                    models.TagLockerPermission.locker_id == locker.id,
                ).first()
                if permissao:
                    db.delete(permissao)
                    db.commit()

    # Prepara a mensagem amigável de desfecho da operação
    msg_sucesso = "Operação concluída com sucesso" if cast(str, comando.status_execucao) == "sucesso" else "Falha na execução do comando no hardware"

    # Retorna o status consolidado de conclusão do comando
    return schemas.DashboardComandoStatusResponse(
        comando_id=cast(int, comando.id),
        comando=cast(str, comando.comando),
        estado=cast(Any, comando.estado),
        status_execucao=cast(Any, comando.status_execucao),
        tag_hex=cast(Optional[str], comando.tag_hex),
        mensagem=cast(Optional[str], comando.mensagem_retorno) or msg_sucesso,
    )