from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String

from .database import Base


class Tag(Base):
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True, index=True)
    uid = Column(String, unique=True, nullable=False, index=True)
    tipo = Column(String, nullable=False, default="USER")
    ativa = Column(Boolean, nullable=False, default=True)


class AccessLog(Base):
    __tablename__ = "access_logs"

    id = Column(Integer, primary_key=True, index=True)
    tag_uid = Column(String, nullable=True, index=True)
    evento = Column(String, nullable=False)
    data_hora = Column(DateTime, nullable=False, default=datetime.now)


class Locker(Base):
    __tablename__ = "locker"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    porta_fechada = Column(Boolean, nullable=False, default=True)
    trava_aberta = Column(Boolean, nullable=False, default=False)