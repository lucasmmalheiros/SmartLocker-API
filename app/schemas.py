
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ==================================================
# TAGS
# ==================================================

class TagCreate(BaseModel):
    uid: str = Field(min_length=1, max_length=100)
    tipo: Literal["USER", "ADMIN"] = "USER"


class TagUpdateStatus(BaseModel):
    ativa: bool


class TagPermissionCreate(BaseModel):
    locker_id: int = Field(gt=0)


# Dados de uma TAG recebida do ESP32
class Esp32TagCreate(BaseModel):
    uid: str = Field(min_length=1, max_length=100)
    tipo: Literal["USER", "ADMIN"] = "USER"


# ==================================================
# ACESSO
# ==================================================

class AccessRequest(BaseModel):
    tag_uid: str = Field(min_length=1, max_length=100)
    locker_id: int = Field(gt=0)


# ==================================================
# HISTÓRICO DE ACESSO
# ==================================================

class AccessLogCreate(BaseModel):
    tag_uid: str | None = Field(default=None, max_length=100)
    locker_id: int | None = Field(default=None, gt=0)

    evento: Literal[
        "ACESSO_AUTORIZADO",
        "ACESSO_NEGADO",
        "PORTA_ABERTA",
        "PORTA_FECHADA",
        "TRAVA_ABERTA",
        "TRAVA_FECHADA",
        "TAG_CADASTRADA",
        "TAG_DESATIVADA",
        "TAG_REATIVADA",
        "RESET_FABRICA",
        "TAG_ADMIN_CADASTRADA",
    ]


# Evento enviado pelo ESP32
class Esp32LogCreate(BaseModel):
    mac_address: str = Field(min_length=1, max_length=17)
    tag_uid: str | None = Field(default=None, max_length=100)

    evento: Literal[
        "ACESSO_AUTORIZADO",
        "ACESSO_NEGADO",
        "PORTA_ABERTA",
        "PORTA_FECHADA",
        "TRAVA_ABERTA",
        "TRAVA_FECHADA",
        "TAG_CADASTRADA",
        "TAG_DESATIVADA",
        "TAG_REATIVADA",
        "RESET_FABRICA",
        "TAG_ADMIN_CADASTRADA",
    ]


# ==================================================
# ARMÁRIOS
# ==================================================

class LockerCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=100)
    configuracoes: dict = Field(default_factory=dict)
    porta_fechada: bool = True
    trava_aberta: bool = False


class LockerUpdate(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=100)
    configuracoes: dict | None = None
    porta_fechada: bool | None = None
    trava_aberta: bool | None = None


class LockerResponse(BaseModel):
    id: int
    identificador: str
    nome: str
    configuracoes: dict
    porta_fechada: bool
    trava_aberta: bool

    model_config = ConfigDict(from_attributes=True)


# Cadastro ou sincronização de um armário pelo ESP32
class Esp32LockerCreate(BaseModel):
    mac_address: str = Field(min_length=1, max_length=17)
    nome: str = Field(min_length=1, max_length=100)
    configuracoes: dict = Field(default_factory=dict)

    @field_validator("mac_address")
    @classmethod
    def validar_mac_address(cls, valor: str) -> str:
        valor = valor.strip().upper()

        partes = valor.split(":")

        if (
            len(partes) != 6
            or any(
                len(parte) != 2
                or any(caractere not in "0123456789ABCDEF" for caractere in parte)
                for parte in partes
            )
        ):
            raise ValueError(
                "O MAC deve estar no formato XX:XX:XX:XX:XX:XX."
            )

        return valor


# Resposta com os dados do armário para integração
class Esp32LockerResponse(BaseModel):
    id: int
    identificador: str
    mac_address: str | None
    nome: str
    configuracoes: dict
    ativo: bool
    porta_fechada: bool
    trava_aberta: bool

    model_config = ConfigDict(from_attributes=True)


class LockerEvent(BaseModel):
    evento: Literal[
        "PORTA_ABERTA",
        "PORTA_FECHADA",
        "TRAVA_ABERTA",
        "TRAVA_FECHADA",
    ]


# Estado informado pelo ESP32
class Esp32LockerState(BaseModel):
    mac_address: str = Field(min_length=1, max_length=17)
    porta_fechada: bool
    trava_aberta: bool

    @field_validator("mac_address")
    @classmethod
    def validar_mac_address(cls, valor: str) -> str:
        valor = valor.strip().upper()
        partes = valor.split(":")

        if (
            len(partes) != 6
            or any(
                len(parte) != 2
                or any(caractere not in "0123456789ABCDEF" for caractere in parte)
                for parte in partes
            )
        ):
            raise ValueError(
                "O MAC deve estar no formato XX:XX:XX:XX:XX:XX."
            )

        return valor


# ==================================================
# COMANDOS PENDENTES
# ==================================================

class ComandoCreate(BaseModel):
    comando: Literal[
        "ABRIR_PORTA",
        "LER_NOVA_TAG",
    ]


class ComandoStatusUpdate(BaseModel):
    status: Literal[
        "PENDENTE",
        "EXECUTADO",
        "FALHA",
    ]


class ComandoResolucaoManual(BaseModel):
    status: Literal["EXECUTADO", "FALHA"]
    motivo: str = Field(min_length=5, max_length=500)


# Comando que o ESP32 recebe da API
class Esp32ComandoResponse(BaseModel):
    id: int
    locker_id: int
    comando: Literal[
        "ABRIR_PORTA",
        "LER_NOVA_TAG",
    ]
    status: Literal[
        "PENDENTE",
        "EM_EXECUCAO",
        "EXECUTADO",
        "FALHA",
    ]
    data_criacao: datetime
    expira_em: datetime

    model_config = ConfigDict(from_attributes=True)



# Confirmação de execução de um comando pelo ESP32
class Esp32ComandoConclusao(BaseModel):
    mac_address: str = Field(min_length=1, max_length=17)
    status: Literal["EXECUTADO", "FALHA"]


# ==================================================
# LEITURAS TEMPORÁRIAS
# ==================================================

class LeituraTemporariaCreate(BaseModel):
    uid: str = Field(min_length=1, max_length=100)
    locker_id: int = Field(gt=0)
    expira_em: datetime


class LeituraTemporariaResponse(BaseModel):
    id: int
    locker_id: int
    uid: str
    data_criacao: datetime
    expira_em: datetime
    utilizada: bool

    model_config = ConfigDict(from_attributes=True)


# Leitura de TAG recebida do ESP32 durante cadastro remoto
class Esp32LeituraTemporariaCreate(BaseModel):
    mac_address: str = Field(min_length=1, max_length=17)
    uid: str = Field(min_length=1, max_length=100)

    @field_validator("mac_address")
    @classmethod
    def validar_mac_address(cls, valor: str) -> str:
        valor = valor.strip().upper()
        partes = valor.split(":")

        if (
            len(partes) != 6
            or any(
                len(parte) != 2
                or any(caractere not in "0123456789ABCDEF" for caractere in parte)
                for parte in partes
            )
        ):
            raise ValueError(
                "O MAC deve estar no formato XX:XX:XX:XX:XX:XX."
            )

        return valor
