# app/schemas.py

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


# =============================================================================
# 1. VALIDADORES CUSTOMIZADOS E REUTILIZÁVEIS
# =============================================================================

def normalizar_hex_string(valor: Optional[str]) -> Optional[str]:
    """
    Função utilitária para limpar e padronizar UIDs de TAGs RFID/NFC.
    Converte para maiúsculas e remove espaços extras.
    Retorna None se o valor recebido for nulo.
    """
    if valor is None:
        return None
    
    limpo = valor.strip().upper()
    if not limpo:
        return None
        
    # Garante que a string contenha apenas caracteres hexadecimais válidos (0-9, A-F)
    if any(caractere not in "0123456789ABCDEF" for caractere in limpo):
        raise ValueError("O UID da TAG deve conter apenas caracteres hexadecimais válidos (0-9, A-F).")
        
    return limpo


def normalizar_mac_address(valor: str) -> str:
    """
    Função utilitária para limpar e validar o endereço MAC do ESP32.
    Aceita o formato com ou sem separadores (ex: "AA:BB:CC:DD:EE:FF" ou "AABBCCDDEEFF")
    e padroniza para 12 caracteres hexadecimais em maiúsculas.
    """
    if not valor:
        raise ValueError("O MAC Address não pode ser vazio.")
        
    limpo = valor.replace(":", "").replace("-", "").strip().upper()
    
    if len(limpo) != 12 or any(caractere not in "0123456789ABCDEF" for caractere in limpo):
        raise ValueError("O MAC Address deve conter exatamente 12 caracteres hexadecimais (ex: 'AABBCCDDEEFF').")
        
    return limpo


# =============================================================================
# 2. SCHEMAS EXCLUSIVOS DA DASHBOARD (/dashboard/*)
# =============================================================================

# -----------------------------------------------------------------------------
# Autenticação e Login na Dashboard (`POST /dashboard/lockers`)
# -----------------------------------------------------------------------------
class DashboardAuthRequest(BaseModel):
    """
    Payload de entrada enviado pelo painel web para vincular/autenticar a Dashboard em um armário.
    """
    nome: str = Field(
        ..., 
        min_length=1, 
        max_length=100, 
        description="Nome único do armário cadastrado no banco (ex: 'Armario_01')."
    )
    senha_maquina: str = Field(
        ..., 
        min_length=1, 
        max_length=128, 
        description="Senha de acesso configurada para a máquina durante o setup."
    )


class DashboardAuthResponse(BaseModel):
    """
    Resposta retornada após a autenticação bem-sucedida na Dashboard.
    Fornece o token de sessão Bearer e os dados cadastrais do armário.
    """
    token: str = Field(..., description="Token de sessão Bearer aleatório e temporário emitido pela API.")
    tipo_token: str = Field("bearer", description="Tipo do esquema de autorização HTTP.")
    maquina_id: int = Field(..., description="Identificador numérico do armário no banco de dados.")
    identificador: str = Field(..., description="UUIDv4 permanente do armário.")
    nome: str = Field(..., description="Nome cadastrado da máquina.")
    tag_mestre: Optional[str] = Field(None, description="UID em Hexadecimal maiúsculo da TAG Administrador (Master).")
    configurado: bool = Field(..., description="Indica se o armário já concluiu o setup inicial via ESP32.")
    estado_maquina: str = Field(..., description="Estado atual da máquina de estados (FSM) do ESP32.")
    receber_comando: bool = Field(..., description="Indica se a máquina está em modo propício para receber comandos remotos.")

    @field_validator("tag_mestre", mode="before")
    @classmethod
    def validar_tag_mestre(cls, v):
        return normalizar_hex_string(v)


# -----------------------------------------------------------------------------
# Logs e Auditoria da Dashboard (`GET /dashboard/lockers/{id}/logs`)
# -----------------------------------------------------------------------------
class DashboardLogItemResponse(BaseModel):
    """
    Representação individual de um registro de histórico/evento para exibição na Dashboard.
    """
    id: int = Field(..., description="Identificador numérico do log.")
    evento: str = Field(..., description="Chave de evento padronizada (ex: 'ACESSO_AUTORIZADO', 'RESET_FABRICA').")
    tag_hex: Optional[str] = Field(None, description="UID da TAG envolvida em formato Hexadecimal maiúsculo, ou null.")
    data_hora: str = Field(..., description="Data e hora formatadas no padrão brasileiro ('DD/MM/AAAA HH:MM:SS').")
    origem: str = Field(..., description="Procedência explícita do evento: 'ESP32' (hardware) ou 'DASHBOARD' (web).")

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        return normalizar_hex_string(v)


class DashboardLogsListResponse(BaseModel):
    """
    Resposta envelope utilizada no polling delta do histórico da Dashboard.
    Permite à interface identificar se houve novos eventos desde a última consulta.
    """
    houve_alteracao: bool = Field(..., description="True se existirem novos logs além do 'ultimo_log_id' informado.")
    ultimo_log_id: Optional[int] = Field(None, description="Maior ID de log disponível na base de dados.")
    logs: list[DashboardLogItemResponse] = Field(default_factory=list, description="Lista dos eventos de histórico.")


# -----------------------------------------------------------------------------
# Gerenciamento de TAGs na Dashboard (`GET/POST/DELETE /dashboard/lockers/{id}/tags`)
# -----------------------------------------------------------------------------
class DashboardTagItemResponse(BaseModel):
    """
    Representação de uma TAG autorizada retornada na listagem de permissões do armário.
    """
    id: int = Field(..., description="ID da TAG na tabela 'tags'.")
    tag_hex: str = Field(..., description="UID em formato Hexadecimal maiúsculo sem separadores.")
    tipo: Literal["USER", "ADMIN"] = Field("USER", description="Tipo da TAG: 'USER' para usuários comuns ou 'ADMIN' para Master.")
    ativa: bool = Field(True, description="Status de ativação da TAG no sistema.")

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        return normalizar_hex_string(v)


class DashboardAddTagRequest(BaseModel):
    """
    Payload enviado pela Dashboard para enfileirar a adição de uma TAG (ex: lida no NFC do smartphone).
    """
    comando: Literal["ADICIONAR_TAG"] = Field("ADICIONAR_TAG", description="Comando para inclusão de TAG.")
    tag_hex: str = Field(..., description="UID da nova TAG em formato Hexadecimal maiúsculo.")

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        res = normalizar_hex_string(v)
        if not res:
            raise ValueError("O UID da TAG (tag_hex) é obrigatório.")
        return res


# -----------------------------------------------------------------------------
# Enfileiramento e Status de Comandos Remotos
# -----------------------------------------------------------------------------
class DashboardComandoEnfileiradoResponse(BaseModel):
    """
    Resposta retornada imediatamente após a Dashboard solicitar um comando remoto.
    Indica que a requisição foi aceita e inserida na fila 'comandos_pendentes'.
    """
    message: str = Field(..., description="Mensagem informativa de confirmação.")
    comando_id: int = Field(..., description="ID do comando gerado para acompanhamento via polling.")
    comando: str = Field(..., description="Tipo do comando enfileirado ('ADICIONAR_TAG', 'REMOVER_TAG', etc.).")
    tag_hex: Optional[str] = Field(None, description="UID da TAG envolvida, se aplicável.")
    estado: str = Field("Pendente", description="Estado inicial na fila de comandos.")
    status_execucao: Optional[str] = Field(None, description="Resultado da execução (null enquanto pendente).")

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        return normalizar_hex_string(v)


class DashboardComandoStatusResponse(BaseModel):
    """
    Resposta detalhada retornada na consulta de polling do status de um comando (`GET /dashboard/comandos/{comando_id}`).
    """
    comando_id: int = Field(..., description="ID do comando consultado.")
    comando: str = Field(..., description="Tipo do comando.")
    estado: Literal["Pendente", "Em Execução", "Executado"] = Field(..., description="Fase atual do ciclo de vida.")
    status_execucao: Optional[Literal["sucesso", "falha"]] = Field(None, description="Resultado final reportado pelo ESP32.")
    tag_hex: Optional[str] = Field(None, description="UID processado no comando (ex: TAG lida no leitor MFRC522).")
    mensagem: Optional[str] = Field(None, description="Mensagem descritiva do resultado da operação.")

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        return normalizar_hex_string(v)


# -----------------------------------------------------------------------------
# Diagnóstico e Estado em Tempo Real (`GET /dashboard/lockers/{id}/estado`)
# -----------------------------------------------------------------------------
class DashboardLockerEstadoResponse(BaseModel):
    """
    Diagnóstico completo em tempo real da máquina para atualização dos elementos visuais da Dashboard.
    """
    maquina_id: int = Field(..., description="ID numérico do armário.")
    nome: str = Field(..., description="Nome do armário.")
    online: bool = Field(..., description="True se a última comunicação do ESP32 foi registrada nos últimos 90 segundos.")
    ultima_comunicacao: Optional[str] = Field(None, description="Carimbo de data/hora formatado do último heartbeat.")
    configurado: bool = Field(..., description="Sinaliza se o armário já passou pelo setup inicial.")
    porta_fechada: bool = Field(..., description="Estado do sensor de fim de curso (True = Fechada).")
    trava_aberta: bool = Field(..., description="Estado do relé da trava (True = Solenoide Aberto).")
    estado_maquina: str = Field(..., description="Estado da FSM do ESP32.")
    receber_comando: bool = Field(..., description="Flag de permissão para enfileirar novos comandos.")


# =============================================================================
# 3. SCHEMAS EXCLUSIVOS DO ESP32 (/esp32/*)
# =============================================================================

# -----------------------------------------------------------------------------
# Provisionamento Inicial e Reset (`POST/DELETE /esp32/lockers`)
# -----------------------------------------------------------------------------
class Esp32LockerRegisterRequest(BaseModel):
    """
    Payload enviado pelo ESP32 ao concluir a configuração Bluetooth inicial (`ESTADO_SOLICITAR_TAG_ADMIN_BT`).
    """
    mac_address: str = Field(..., description="Endereço MAC da interface Wi-Fi do ESP32.")
    nome: str = Field(..., min_length=1, max_length=100, description="Nome configurado para a máquina.")
    senha_maquina: str = Field(..., min_length=1, max_length=128, description="Senha definida para o armário.")
    tag_master: str = Field(..., description="UID da TAG Administrador lida durante o setup Bluetooth.")
    configurado: bool = Field(True, description="Sinaliza que o setup local foi finalizado.")

    @field_validator("mac_address")
    @classmethod
    def validar_mac(cls, v):
        return normalizar_mac_address(v)

    @field_validator("tag_master", mode="before")
    @classmethod
    def validar_tag_master(cls, v):
        res = normalizar_hex_string(v)
        if not res:
            raise ValueError("O UID da TAG Administrador (tag_master) é obrigatório.")
        return res


# -----------------------------------------------------------------------------
# Atualização de Estado Físico e Heartbeat (`POST /esp32/lockers/{mac}/estado`)
# -----------------------------------------------------------------------------
class Esp32LockerStateUpdateRequest(BaseModel):
    """
    Payload enviado pelo ESP32 para reportar a leitura instantânea dos sensores,
    o estado atual da FSM e a permissão para recebimento de comandos remotos.
    """
    porta_fechada: bool = Field(..., description="Estado do sensor fim de curso (True = Fechada).")
    trava_aberta: bool = Field(..., description="Estado do relé da trava elétrica (True = Aberta/Solenoide recuado).")
    estado_maquina: str = Field(..., description="Estado atual da FSM do ESP32 (ex: 'ESTADO_PADRAO').")
    receber_comando: bool = Field(..., description="Indica se o armário está apto a receber comandos remotos da Dashboard no momento.")

# -----------------------------------------------------------------------------
# Sincronização de Cadastro Local de TAGs (`POST/DELETE /esp32/lockers/{mac}/tags`)
# -----------------------------------------------------------------------------
class Esp32TagSyncRequest(BaseModel):
    """
    Payload enviado pelo ESP32 ao cadastrar ou remover uma TAG localmente via botão físico.
    """
    uid_hex: str = Field(..., description="UID da TAG capturada no leitor MFRC522.")
    origem: Literal["esp32", "ESP32"] = Field("esp32", description="Sinalizador de origem do evento.")

    @field_validator("uid_hex", mode="before")
    @classmethod
    def validar_uid(cls, v):
        res = normalizar_hex_string(v)
        if not res:
            raise ValueError("O UID da TAG (uid_hex) é obrigatório.")
        return res


# -----------------------------------------------------------------------------
# Atendimento da Fila de Comandos (Polling e Conclusão)
# -----------------------------------------------------------------------------
class Esp32ComandoItemResponse(BaseModel):
    """
    Estrutura do comando devolvido ao ESP32 durante a consulta periódica de polling (`GET /esp32/lockers/{mac}/comandos`).
    """
    id: int = Field(..., description="ID único do comando na tabela 'comandos_pendentes'.")
    locker_id: int = Field(..., description="ID do armário.")
    comando: str = Field(..., description="Tipo da ação a executar ('ADICIONAR_TAG', 'ABRIR_PORTA', etc.).")
    tag_hex: Optional[str] = Field(None, description="UID da TAG caso o comando exija (ex: 'ADICIONAR_TAG' ou 'REMOVER_TAG').")
    estado: str = Field(..., description="Estado do comando (retornado como 'Em Execução' ao ser entregue ao ESP32).")

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        return normalizar_hex_string(v)

    model_config = ConfigDict(from_attributes=True)


class Esp32ComandoEmExecucaoRequest(BaseModel):
    """
    Payload enviado pelo ESP32 no endpoint `PATCH /esp32/comandos/{id}/em-execucao` para confirmar o processamento.
    """
    mac_address: str = Field(..., description="MAC Address do dispositivo.")
    comando: str = Field(..., description="Tipo do comando em processamento.")

    @field_validator("mac_address")
    @classmethod
    def validar_mac(cls, v):
        return normalizar_mac_address(v)


class Esp32ComandoConcluidoRequest(BaseModel):
    """
    Payload enviado pelo ESP32 no endpoint `PATCH /esp32/comandos/{id}/concluido` notificando o resultado do acionamento.
    """
    mac_address: str = Field(..., description="MAC Address do dispositivo.")
    comando: str = Field(..., description="Tipo do comando concluído.")
    status_execucao: Literal["sucesso", "falha"] = Field(..., description="Resultado final no hardware.")
    tag_hex: Optional[str] = Field(None, description="UID lido no hardware (obrigatório para comando 'LER_NOVA_TAG' com sucesso).")
    mensagem_retorno: Optional[str] = Field(None, description="Mensagem textual explicativa do resultado.")

    @field_validator("mac_address")
    @classmethod
    def validar_mac(cls, v):
        return normalizar_mac_address(v)

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        return normalizar_hex_string(v)


# -----------------------------------------------------------------------------
# Push de Logs e Eventos do ESP32 (`POST /esp32/logs`)
# -----------------------------------------------------------------------------
class Esp32LogPushRequest(BaseModel):
    """
    Payload enviado pelo ESP32 para notificar eventos presenciais (acessos com TAG, tentativas negadas, etc.).
    """
    mac_address: str = Field(..., description="MAC Address do ESP32.")
    evento: str = Field(..., description="Chave identificadora do evento (ex: 'ACESSO_AUTORIZADO', 'ACESSO_NEGADO_TAG_INVALIDA').")
    status: Optional[str] = Field(None, description="Status da operação ('sucesso' ou 'falha').")
    tag_hex: Optional[str] = Field(None, description="UID da TAG aproximada no leitor MFRC522.")

    @field_validator("mac_address")
    @classmethod
    def validar_mac(cls, v):
        return normalizar_mac_address(v)

    @field_validator("tag_hex", mode="before")
    @classmethod
    def validar_tag(cls, v):
        return normalizar_hex_string(v)