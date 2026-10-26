# app/models.py

from datetime import datetime
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    JSON,
    UniqueConstraint,
)

from .database import Base


# =============================================================================
# 1. TABELA DE TAGS RFID / NFC (`tags`)
# =============================================================================
class Tag(Base):
    """
    Modelo representativo do cadastro centralizado de cartões, chaveiros e adesivos RFID/NFC.
    Armazena o identificador físico (UID) retornado pelos leitores MFRC522 ou leitores mobile.
    """
    __tablename__ = "tags"

    # Chave primária autoincrementada para identificação interna nas relações do banco de dados.
    id = Column(Integer, primary_key=True, index=True)

    # Identificador único hexadecimal do chip NFC/RFID, gravado obrigatoriamente em
    # letras maiúsculas sem pontuação (exemplo: "A1B2C3D4").
    # Possui restrição de unicidade ('unique=True') e índice ('index=True') para busca rápida.
    uid = Column(
        String,
        unique=True,
        nullable=False,
        index=True,
    )

    # Define o nível de privilégio da TAG no ecossistema:
    # - "USER": TAG padrão atribuída a usuários finais para abertura de armários específicos.
    # - "ADMIN": TAG Mestre utilizada no ESP32 para rotinas locais de configuração/reset.
    tipo = Column(
        String,
        nullable=False,
        default="USER",
    )

    # Flag booleana de controle do ciclo de vida da TAG.
    # Se 'False', a TAG permanece no banco para histórico, mas o acesso presencial é negado.
    ativa = Column(
        Boolean,
        nullable=False,
        default=True,
    )


# =============================================================================
# 2. TABELA DE ARMÁRIOS / MÁQUINAS (`locker`)
# =============================================================================
class Locker(Base):
    """
    Modelo centralizador do armário físico (hardware ESP32).
    Armazena o estado dos sensores mecânicos, a FSM (máquina de estados do microcontrolador),
    as credenciais de login da Dashboard e os carimbos de conectividade em tempo real.
    """
    __tablename__ = "locker"

    # Chave primária autoincrementada do armário no sistema.
    id = Column(Integer, primary_key=True, index=True)

    # Identificador universal único (UUIDv4) imutável gerado na criação do registro.
    identificador = Column(
        String,
        unique=True,
        nullable=False,
        index=True,
        default=lambda: str(uuid.uuid4()),
    )

    # Endereço físico MAC da placa Wi-Fi do ESP32 (exemplo: "AABBCCDDEEFF").
    # Fica nulo antes do provisionamento inicial da máquina e é indexado para autenticação.
    mac_address = Column(
        String(12),
        unique=True,
        nullable=True,
        index=True,
    )

    # Nome amigável e exclusivo do armário (exemplo: "Armario_Bloco_A").
    # Utilizado pela Dashboard para realizar a busca e o procedimento de autenticação/login.
    nome = Column(
        String,
        unique=True,
        nullable=False,
        index=True,
    )

    # Objeto JSON estruturado que armazena os hashes de senha da máquina,
    # tokens de sessão da Dashboard e parâmetros operacionais de configuração.
    configuracoes = Column(
        JSON,
        nullable=False,
        default=dict,
    )

    # Define se a máquina está cadastralmente habilitada a operar no sistema central.
    ativo = Column(
        Boolean,
        nullable=False,
        default=True,
    )

    # Sinaliza se a máquina concluiu com êxito o fluxo de setup Bluetooth local e
    # realizou a chamada de inicialização ('POST /esp32/lockers').
    configurado = Column(
        Boolean,
        nullable=False,
        default=False,
    )

    # Estado físico informado pelo sensor fim de curso da porta.
    # - True: Porta encostada/fechada.
    # - False: Porta aberta.
    porta_fechada = Column(
        Boolean,
        nullable=False,
        default=True,
    )

    # Estado do acionador mecânico da trava (relé / solenoide).
    # - True: Solenoide acionado / trava recolhida.
    # - False: Trava bloqueada na posição de descanso.
    trava_aberta = Column(
        Boolean,
        nullable=False,
        default=False,
    )

    # Carimbo de data/hora (horário de Brasília) atualizado em toda requisição HTTP do ESP32.
    # Utilizado pela Dashboard para verificar em tempo real se o armário está Online (<= 90s).
    ultima_comunicacao = Column(
        DateTime,
        nullable=True,
    )

    # Reflete o estado atual da FSM (Finite State Machine) no código C++ do ESP32:
    # "ESTADO_PADRAO", "ESTADO_TRAVA_ABERTA", "ESTADO_BLUETOOTH", "ESTADO_GERENCIAR_TAG", "ESTADO_RESET".
    estado_maquina = Column(
        String,
        nullable=False,
        default="ESTADO_PADRAO",
    )

    # Flag de bloqueio mantida dinamicamente pela API.
    # Quando o ESP32 entra em modos manuais/locais (ex: Bluetooth ou Reset), esta flag passa para
    # 'False', impedindo a Dashboard de enfileirar novos comandos enquanto o operador estiver presencialmente na máquina.
    receber_comando = Column(
        Boolean,
        nullable=False,
        default=True,
    )


# =============================================================================
# 3. TABELA DE PERMISSÕES DE ACESSO (`tag_locker_permissions`)
# =============================================================================
class TagLockerPermission(Base):
    """
    Tabela de associação de N-para-N que vincula uma TAG de usuário ("USER")
    a um ou mais armários específicos nos quais ela possui permissão de abertura.
    """
    __tablename__ = "tag_locker_permissions"

    # Chave primária da permissão.
    id = Column(Integer, primary_key=True, index=True)

    # Identificador da TAG vinculada (chave estrangeira apontando para 'tags.id').
    tag_id = Column(
        Integer,
        ForeignKey("tags.id"),
        nullable=False,
        index=True,
    )

    # Identificador do armário autorizado (chave estrangeira apontando para 'locker.id').
    locker_id = Column(
        Integer,
        ForeignKey("locker.id"),
        nullable=False,
        index=True,
    )

    # Restrição de unicidade composta para evitar a duplicação de vínculos do mesmo par (TAG, Armário).
    __table_args__ = (
        UniqueConstraint(
            "tag_id",
            "locker_id",
            name="uq_tag_locker_permission",
        ),
    )


# =============================================================================
# 4. TABELA DE HISTÓRICO E AUDITORIA (`access_logs`)
# =============================================================================
class AccessLog(Base):
    """
    Armazena a trilha completa de auditoria temporal de eventos operacionais.
    Registra tentativas de acesso físico, comandos remotos enviados pela Dashboard,
    mudanças de estado de sensores e falhas técnicas do sistema.
    """
    __tablename__ = "access_logs"

    # Chave primária do registro de log.
    id = Column(Integer, primary_key=True, index=True)

    # Identificador do armário onde o evento ocorreu (opcional para logs globais do sistema).
    locker_id = Column(
        Integer,
        ForeignKey("locker.id"),
        nullable=True,
        index=True,
    )

    # UID da TAG associada ao acionamento (opcional em comandos de abertura remota sem TAG).
    tag_uid = Column(
        String,
        nullable=True,
        index=True,
    )

    # Chave identificadora do evento padronizada no sistema.
    # Ex: "ACESSO_AUTORIZADO", "RESET_FABRICA", "COMANDO_ABRIR_PORTA_SUCESSO".
    evento = Column(
        String,
        nullable=False,
    )

    # Campo obrigatório que indica a procedência do log para transparência ao usuário:
    # - "ESP32": Eventos gerados diretamente pelo hardware/sensores presenciais.
    # - "DASHBOARD": Eventos disparados a partir da interface de gerenciamento web.
    origem = Column(
        String,
        nullable=False,
        default="ESP32",
    )

    # Carimbo de data/hora do momento do registro (convertido para o fuso de Brasília).
    data_hora = Column(
        DateTime,
        nullable=False,
        default=datetime.now,
    )


# =============================================================================
# 5. TABELA DE FILA ASSÍNCRONA DE COMANDOS (`comandos_pendentes`)
# =============================================================================
class ComandoPendente(Base):
    """
    Tabela que atua como uma fila assíncrona para troca de comandos entre a Dashboard e o ESP32.
    A Dashboard insere uma solicitação e o ESP32 consome a fila periodicamente via polling HTTP.
    """
    __tablename__ = "comandos_pendentes"

    # Chave primária do comando.
    id = Column(Integer, primary_key=True, index=True)

    # Armário que deve executar a ação.
    locker_id = Column(
        Integer,
        ForeignKey("locker.id"),
        nullable=False,
        index=True,
    )

    # Tipo da ação a ser executada no hardware:
    # "ADICIONAR_TAG", "REMOVER_TAG", "LER_NOVA_TAG", "ABRIR_PORTA".
    comando = Column(
        String,
        nullable=False,
    )

    # Campo de dados unificado:
    # - Na entrada ("ADICIONAR_TAG" / "REMOVER_TAG"): Armazena a TAG enviada pela Dashboard.
    # - Na saída ("LER_NOVA_TAG"): Recebe o UID capturado pelo ESP32 no leitor RFID MFRC522.
    tag_hex = Column(
        String,
        nullable=True,
    )

    # Ciclo de vida do processamento do comando:
    # "Pendente" (aguardando ESP32) -> "Em Execução" (ESP32 processando) -> "Executado" (finalizado).
    estado = Column(
        String,
        nullable=False,
        default="Pendente",
        index=True,
    )

    # Resultado do acionamento no hardware reportado pelo ESP32:
    # "sucesso", "falha" ou None (enquanto não concluído).
    status_execucao = Column(
        String,
        nullable=True,
    )

    # Detalhamento textual informativo sobre a execução do comando (ex: mensagem de erro do leitor).
    mensagem_retorno = Column(
        String,
        nullable=True,
    )

    # Carimbo de data/hora da criação do comando na fila pela Dashboard.
    data_criacao = Column(
        DateTime,
        nullable=False,
        default=datetime.now,
    )

# NOTA DE ARQUITETURA:
# A tabela 'leituras_temporarias' presente nas versões antigas foi REMOVIDA.
# A funcionalidade de captura de TAGs passou a ser resolvida de forma mais limpa e
# atômica no campo 'tag_hex' da própria tabela 'comandos_pendentes' após o encerramento
# do comando 'LER_NOVA_TAG'.