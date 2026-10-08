from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from . import models
from .schemas import (
    AccessLogCreate,
    AccessRequest,
    LockerCreate,
    LockerEvent,
    LockerUpdate,
    TagCreate
)

app = FastAPI(
    title="Smart Locker API",
    description="API do sistema Smart Locker",
    version="1.0.0"
)

Base.metadata.create_all(bind=engine)


@app.get("/")
def root():
    return {
        "message": "Smart Locker API funcionando!"
    }


# =========================
# TAGS
# =========================

@app.get("/tags")
def listar_tags(db: Session = Depends(get_db)):
    return db.query(models.Tag).all()


@app.post("/tags")
def criar_tag(tag: TagCreate, db: Session = Depends(get_db)):
    # Verifica se a TAG já está cadastrada
    tag_existente = db.query(models.Tag).filter(
        models.Tag.uid == tag.uid
    ).first()

    if tag_existente is not None:
        raise HTTPException(
            status_code=400,
            detail="TAG já cadastrada"
        )

    nova_tag = models.Tag(
        uid=tag.uid,
        tipo=tag.tipo
    )

    db.add(nova_tag)
    db.flush()

    novo_log = models.AccessLog(
        tag_uid=tag.uid,
        evento="TAG_CADASTRADA"
    )

    db.add(novo_log)

    db.commit()
    db.refresh(nova_tag)

    return nova_tag


@app.get("/tags/{uid}")
def buscar_tag(uid: str, db: Session = Depends(get_db)):
    tag = db.query(models.Tag).filter(models.Tag.uid == uid).first()

    if tag is None:
        raise HTTPException(
            status_code=404,
            detail="TAG não encontrada"
        )

    return tag


@app.patch("/tags/{uid}/desativar")
def desativar_tag(uid: str, db: Session = Depends(get_db)):
    tag = db.query(models.Tag).filter(models.Tag.uid == uid).first()

    if tag is None:
        raise HTTPException(
            status_code=404,
            detail="TAG não encontrada"
        )

    # Evita registrar o mesmo evento novamente
    if not tag.ativa:
        raise HTTPException(
            status_code=400,
            detail="TAG já está desativada"
        )

    tag.ativa = False

    novo_log = models.AccessLog(
        tag_uid=tag.uid,
        evento="TAG_DESATIVADA"
    )

    db.add(novo_log)

    db.commit()
    db.refresh(tag)

    return tag


@app.patch("/tags/{uid}/reativar")
def reativar_tag(uid: str, db: Session = Depends(get_db)):
    tag = db.query(models.Tag).filter(models.Tag.uid == uid).first()

    if tag is None:
        raise HTTPException(
            status_code=404,
            detail="TAG não encontrada"
        )

    # Evita registrar o mesmo evento novamente
    if tag.ativa:
        raise HTTPException(
            status_code=400,
            detail="TAG já está ativa"
        )

    tag.ativa = True

    novo_log = models.AccessLog(
        tag_uid=tag.uid,
        evento="TAG_REATIVADA"
    )

    db.add(novo_log)

    db.commit()
    db.refresh(tag)

    return tag


# =========================
# ACCESS
# =========================

@app.post("/access")
def verificar_acesso(
    acesso: AccessRequest,
    db: Session = Depends(get_db)
):
    tag = db.query(models.Tag).filter(
        models.Tag.uid == acesso.tag_uid
    ).first()

    # TAG não cadastrada
    if tag is None:
        novo_log = models.AccessLog(
            tag_uid=acesso.tag_uid,
            evento="ACESSO_NEGADO"
        )

        db.add(novo_log)
        db.commit()

        return {
            "autorizado": False,
            "evento": "ACESSO_NEGADO",
            "motivo": "TAG_NAO_CADASTRADA"
        }

    # TAG cadastrada, mas desativada
    if not tag.ativa:
        novo_log = models.AccessLog(
            tag_uid=tag.uid,
            evento="ACESSO_NEGADO"
        )

        db.add(novo_log)
        db.commit()

        return {
            "autorizado": False,
            "evento": "ACESSO_NEGADO",
            "motivo": "TAG_DESATIVADA"
        }

    # TAG cadastrada e ativa
    novo_log = models.AccessLog(
        tag_uid=tag.uid,
        evento="ACESSO_AUTORIZADO"
    )

    db.add(novo_log)
    db.commit()

    return {
        "autorizado": True,
        "evento": "ACESSO_AUTORIZADO",
        "motivo": "TAG_AUTORIZADA"
    }


# =========================
# ACCESS LOGS
# =========================

@app.post("/access-logs")
def criar_access_log(
    log: AccessLogCreate,
    db: Session = Depends(get_db)
):
    novo_log = models.AccessLog(
        tag_uid=log.tag_uid,
        evento=log.evento
    )

    db.add(novo_log)
    db.commit()
    db.refresh(novo_log)

    return novo_log


@app.get("/access-logs")
def listar_access_logs(db: Session = Depends(get_db)):
    return db.query(models.AccessLog).all()


# =========================
# LOCKER
# =========================

@app.post("/locker")
def criar_locker(
    locker: LockerCreate,
    db: Session = Depends(get_db)
):
    novo_locker = models.Locker(
        nome=locker.nome,
        porta_fechada=locker.porta_fechada,
        trava_aberta=locker.trava_aberta
    )

    db.add(novo_locker)
    db.commit()
    db.refresh(novo_locker)

    return novo_locker


@app.get("/locker")
def consultar_locker(db: Session = Depends(get_db)):
    locker = db.query(models.Locker).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Locker não encontrado"
        )

    return locker


@app.patch("/locker")
def atualizar_locker(
    atualizacao: LockerUpdate,
    db: Session = Depends(get_db)
):
    locker = db.query(models.Locker).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Locker não encontrado"
        )

    eventos = []

    # Verifica mudança no estado da porta
    if locker.porta_fechada != atualizacao.porta_fechada:
        if atualizacao.porta_fechada:
            eventos.append("PORTA_FECHADA")
        else:
            eventos.append("PORTA_ABERTA")

    # Verifica mudança no estado da trava
    if locker.trava_aberta != atualizacao.trava_aberta:
        if atualizacao.trava_aberta:
            eventos.append("TRAVA_ABERTA")
        else:
            eventos.append("TRAVA_FECHADA")

    # Atualiza o estado do locker
    locker.porta_fechada = atualizacao.porta_fechada
    locker.trava_aberta = atualizacao.trava_aberta

    # Registra os eventos que aconteceram
    for evento in eventos:
        novo_log = models.AccessLog(
            tag_uid=None,
            evento=evento
        )

        db.add(novo_log)

    db.commit()
    db.refresh(locker)

    return locker


# =========================
# LOCKER EVENTS
# =========================

@app.post("/locker/events")
def registrar_evento_locker(
    evento: LockerEvent,
    db: Session = Depends(get_db)
):
    locker = db.query(models.Locker).first()

    if locker is None:
        raise HTTPException(
            status_code=404,
            detail="Locker não encontrado"
        )

    if evento.evento == "PORTA_ABERTA":
        locker.porta_fechada = False

    elif evento.evento == "PORTA_FECHADA":
        locker.porta_fechada = True

    elif evento.evento == "TRAVA_ABERTA":
        locker.trava_aberta = True

    elif evento.evento == "TRAVA_FECHADA":
        locker.trava_aberta = False

    novo_log = models.AccessLog(
        tag_uid=None,
        evento=evento.evento
    )

    db.add(novo_log)
    db.commit()
    db.refresh(locker)

    return {
        "message": "Evento registrado com sucesso",
        "evento": evento.evento,
        "locker": locker
    }