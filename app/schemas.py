from typing import Literal

from pydantic import BaseModel


class TagCreate(BaseModel):
    uid: str
    tipo: Literal["USER", "ADMIN"] = "USER"


class AccessRequest(BaseModel):
    tag_uid: str


class AccessLogCreate(BaseModel):
    tag_uid: str | None = None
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
        "TAG_ADMIN_CADASTRADA"
    ]


class LockerCreate(BaseModel):
    nome: str
    porta_fechada: bool = True
    trava_aberta: bool = False


class LockerUpdate(BaseModel):
    porta_fechada: bool
    trava_aberta: bool


class LockerEvent(BaseModel):
    evento: Literal[
        "PORTA_ABERTA",
        "PORTA_FECHADA",
        "TRAVA_ABERTA",
        "TRAVA_FECHADA"
    ]