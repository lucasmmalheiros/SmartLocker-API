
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


# ==================================================
# TAGS NFC
# ==================================================

class Tag(Base):
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True, index=True)

    uid = Column(
        String,
        unique=True,
        nullable=False,
        index=True,
    )

    tipo = Column(
        String,
        nullable=False,
        default="USER",
    )

    ativa = Column(
        Boolean,
        nullable=False,
        default=True,
    )


# ==================================================
# ARMÁRIOS
# ==================================================

class Locker(Base):
    __tablename__ = "locker"

    id = Column(Integer, primary_key=True, index=True)

    # Identificador interno e permanente do registro
    identificador = Column(
        String,
        unique=True,
        nullable=False,
        index=True,
        default=lambda: str(uuid.uuid4()),
    )

    # MAC da interface Wi-Fi do ESP32
    # Pode ficar nulo enquanto o armário não estiver vinculado
    mac_address = Column(
        String(17),
        unique=True,
        nullable=True,
        index=True,
    )

    nome = Column(
        String,
        nullable=False,
    )

    configuracoes = Column(
        JSON,
        nullable=False,
        default=dict,
    )

    # Indica se o armário está vinculado e ativo na API
    ativo = Column(
        Boolean,
        nullable=False,
        default=True,
    )

    # Estado informado pelo sensor de fim de curso
    porta_fechada = Column(
        Boolean,
        nullable=False,
        default=True,
    )

    # Estado lógico do acionamento da trava
    # Não representa confirmação física da posição da trava
    trava_aberta = Column(
        Boolean,
        nullable=False,
        default=False,
    )


# ==================================================
# PERMISSÕES DE TAG POR ARMÁRIO
# ==================================================

class TagLockerPermission(Base):
    __tablename__ = "tag_locker_permissions"

    id = Column(Integer, primary_key=True, index=True)

    tag_id = Column(
        Integer,
        ForeignKey("tags.id"),
        nullable=False,
        index=True,
    )

    locker_id = Column(
        Integer,
        ForeignKey("locker.id"),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "tag_id",
            "locker_id",
            name="uq_tag_locker_permission",
        ),
    )


# ==================================================
# HISTÓRICO DE ACESSO E EVENTOS
# ==================================================

class AccessLog(Base):
    __tablename__ = "access_logs"

    id = Column(Integer, primary_key=True, index=True)

    tag_uid = Column(
        String,
        nullable=True,
        index=True,
    )

    # Opcional para permitir registros sem armário associado
    # e preservar históricos antigos durante a migração
    locker_id = Column(
        Integer,
        ForeignKey("locker.id"),
        nullable=True,
        index=True,
    )

    evento = Column(
        String,
        nullable=False,
    )

    data_hora = Column(
        DateTime,
        nullable=False,
        default=datetime.now,
    )


# ==================================================
# COMANDOS PENDENTES PARA O ESP32
# ==================================================

class ComandoPendente(Base):
    __tablename__ = "comandos_pendentes"

    id = Column(Integer, primary_key=True, index=True)

    locker_id = Column(
        Integer,
        ForeignKey("locker.id"),
        nullable=False,
        index=True,
    )

    comando = Column(
        String,
        nullable=False,
    )

    status = Column(
        String,
        nullable=False,
        default="PENDENTE",
        index=True,
    )

    data_criacao = Column(
        DateTime,
        nullable=False,
        default=datetime.now,
    )


# ==================================================
# LEITURAS TEMPORÁRIAS DE TAG
# ==================================================

class LeituraTemporaria(Base):
    __tablename__ = "leituras_temporarias"

    id = Column(Integer, primary_key=True, index=True)

    locker_id = Column(
        Integer,
        ForeignKey("locker.id"),
        nullable=False,
        index=True,
    )

    uid = Column(
        String,
        nullable=False,
        index=True,
    )

    data_criacao = Column(
        DateTime,
        nullable=False,
        default=datetime.now,
    )

    expira_em = Column(
        DateTime,
        nullable=False,
    )

    utilizada = Column(
        Boolean,
        nullable=False,
        default=False,
    )
