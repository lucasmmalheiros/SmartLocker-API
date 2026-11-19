# test_api_consolidada.py
"""
Suíte de Testes Automatizados de Integração e Contrato da Smart Locker API (v3.0.0).
Utiliza 'pytest' e 'FastAPI.testclient.TestClient' com um banco de dados SQLite em memória
para garantir o funcionamento correto e isolado das regras de negócio da Dashboard e do ESP32.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app import main as api
from app import models

# Configuração do banco SQLite isolado em memória com suporte a thread única para execução ágil
engine_teste = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessaoTeste = sessionmaker(autocommit=False, autoflush=False, bind=engine_teste)


@pytest.fixture(autouse=True)
def banco_em_memoria():
    """
    Fixture executada automaticamente antes de cada teste:
    1. Reseta o esquema do banco de dados em memória.
    2. Sobrescreve a dependência 'get_db' da API para usar o banco de teste isolado.
    3. Limpa as alterações ao finalizar o teste.
    """
    Base.metadata.drop_all(bind=engine_teste)
    Base.metadata.create_all(bind=engine_teste)

    def override_get_db():
        db = SessaoTeste()
        try:
            yield db
        finally:
            db.close()

    api.app.dependency_overrides[get_db] = override_get_db
    yield
    api.app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine_teste)


@pytest.fixture
def client():
    """Retorna o cliente HTTP (TestClient) para simulação de chamadas aos endpoints da API."""
    return TestClient(api.app)


def registrar_armario_auxiliar(
    client,
    mac="AABBCCDDEE01",
    nome="Armario_01",
    senha="senha-forte-123",
    tag_master="A1B2C3D4",
):
    """Função auxiliar para cadastrar/provisionar um armário via ESP32 nos testes."""
    return client.post(
        "/esp32/lockers",
        json={
            "mac_address": mac,
            "nome": nome,
            "senha_maquina": senha,
            "tag_master": tag_master,
            "configurado": True,
        },
    )


def token_armario_auxiliar(client, nome="Armario_01", senha="senha-forte-123", mac="AABBCCDDEE01"):
    """Função auxiliar que provisiona um armário e retorna o token de acesso Bearer da Dashboard e o ID."""
    reg = registrar_armario_auxiliar(client, mac=mac, nome=nome, senha=senha)
    assert reg.status_code == 201, reg.text
    r = client.post(
        "/dashboard/lockers",
        json={"nome": nome, "senha_maquina": senha},
    )
    assert r.status_code == 200, r.text
    dados = r.json()
    return dados["token"], dados["maquina_id"]


# =============================================================================
# 1. TESTES DE PROVISIONAMENTO E AUTENTICAÇÃO (ESP32 E DASHBOARD)
# =============================================================================

def test_provisionamento_esp32_salva_senha_como_hash(client):
    """Garante que o registro do ESP32 salve a senha exclusivamente como hash SHA-256 no banco."""
    r = registrar_armario_auxiliar(client)
    assert r.status_code == 201, r.text
    db = SessaoTeste()
    try:
        locker = db.query(models.Locker).one()
        cfg: dict = getattr(locker, "configuracoes", {}) or {}
        auth: dict = cfg.get("dashboard_auth", {})
        assert auth.get("senha_hash") != "senha-forte-123"
        assert len(str(auth.get("senha_hash"))) == 64  # Hash SHA-256 tem 64 chars
    finally:
        db.close()


def test_autenticacao_dashboard_com_senha_correta_emite_token(client):
    """Valida emissão do token Bearer da Dashboard e consulta do estado do armário."""
    token, locker_id = token_armario_auxiliar(client)
    r = client.get(
        f"/dashboard/lockers/{locker_id}/estado",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["maquina_id"] == locker_id


def test_autenticacao_dashboard_com_senha_incorreta_e_rejeitada(client):
    """Rejeita autenticação da Dashboard quando fornecida uma senha incorreta."""
    assert registrar_armario_auxiliar(client).status_code == 201
    r = client.post(
        "/dashboard/lockers",
        json={"nome": "Armario_01", "senha_maquina": "senha-errada"},
    )
    assert r.status_code == 401


def test_acesso_dashboard_com_token_ausente_ou_invalido_e_rejeitado(client):
    """Retorna HTTP 401 para chamadas sem token Bearer ou com token inválido."""
    token, locker_id = token_armario_auxiliar(client)
    # Sem cabeçalho
    assert client.get(f"/dashboard/lockers/{locker_id}/estado").status_code == 401
    # Token falso
    assert (
        client.get(
            f"/dashboard/lockers/{locker_id}/estado",
            headers={"Authorization": "Bearer token_falso_123"},
        ).status_code
        == 401
    )


def test_novo_login_dashboard_revoga_token_anterior(client):
    """Garante que novo login na Dashboard substitua o token de sessão anterior."""
    registrar_armario_auxiliar(client)
    payload = {"nome": "Armario_01", "senha_maquina": "senha-forte-123"}
    t1 = client.post("/dashboard/lockers", json=payload).json()["token"]
    t2 = client.post("/dashboard/lockers", json=payload).json()["token"]
    assert t1 != t2

    # t1 deve ser rejeitado (401)
    assert (
        client.get(
            "/dashboard/lockers/1/estado",
            headers={"Authorization": f"Bearer {t1}"},
        ).status_code
        == 401
    )
    # t2 deve ser aceito (200)
    assert (
        client.get(
            "/dashboard/lockers/1/estado",
            headers={"Authorization": f"Bearer {t2}"},
        ).status_code
        == 200
    )


def test_token_de_um_armario_nao_acessa_outro_armario(client):
    """Confirma o isolamento estrito de permissão entre armários distintos (HTTP 403)."""
    token1, id1 = token_armario_auxiliar(client, mac="AABBCCDDEE01", nome="Armario_01")
    _, id2 = token_armario_auxiliar(client, mac="AABBCCDDEE02", nome="Armario_02")

    r = client.get(
        f"/dashboard/lockers/{id2}/estado",
        headers={"Authorization": f"Bearer {token1}"},
    )
    assert r.status_code == 403


# =============================================================================
# 2. TESTES DAS OPERAÇÕES DA DASHBOARD
# =============================================================================

def test_dashboard_cadastra_e_lista_tags(client):
    """Garante enfileiramento do comando ADICIONAR_TAG pela Dashboard."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Atualiza o heartbeat para colocar o armário como 'online'
    client.post(
        "/esp32/lockers/AABBCCDDEE01/estado",
        json={
            "mac_address": "AABBCCDDEE01",
            "porta_fechada": True,
            "trava_aberta": False,
            "estado_maquina": "ESTADO_PADRAO",
            "receber_comando": True,
        },
    )

    # Enfileira adição de TAG
    r = client.post(
        f"/dashboard/lockers/{locker_id}/tags",
        headers=headers,
        json={"comando": "ADICIONAR_TAG", "tag_hex": "E1E2E3E4"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["comando"] == "ADICIONAR_TAG"
    assert r.json()["tag_hex"] == "E1E2E3E4"


def test_dashboard_abrir_cria_comando_na_fila(client):
    """Garante a geração do comando ABRIR_PORTA vinculado ao armário."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Atualiza o estado físico para online, porta fechada e trava fechada
    client.post(
        "/esp32/lockers/AABBCCDDEE01/estado",
        json={
            "mac_address": "AABBCCDDEE01",
            "porta_fechada": True,
            "trava_aberta": False,
            "estado_maquina": "ESTADO_PADRAO",
            "receber_comando": True,
        },
    )

    r = client.post(f"/dashboard/lockers/{locker_id}/comandos/abrir", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["comando"] == "ABRIR_PORTA"

    db = SessaoTeste()
    try:
        cmd = db.query(models.ComandoPendente).one()
        assert getattr(cmd, "locker_id") == locker_id
        assert getattr(cmd, "comando") == "ABRIR_PORTA"
        assert getattr(cmd, "estado") == "Pendente"
    finally:
        db.close()


def test_dashboard_nao_enfileira_abertura_com_armario_offline(client):
    """Bloqueia comando de abertura remota se o armário estiver offline (sem heartbeat nos últimos 90s)."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Simula estado Offline limpando a data da ultima_comunicacao do armário no banco de teste
    db = SessaoTeste()
    try:
        locker = db.query(models.Locker).filter(models.Locker.id == locker_id).one()
        setattr(locker, "ultima_comunicacao", None)
        db.commit()
    finally:
        db.close()

    r = client.post(f"/dashboard/lockers/{locker_id}/comandos/abrir", headers=headers)
    assert r.status_code == 409
    assert "Offline" in r.json()["detail"]


# =============================================================================
# 3. TESTES DE INTEGRAÇÃO COM HARDWARE ESP32
# =============================================================================

def test_esp32_polling_e_conclusao_de_comando(client):
    """Testa o ciclo completo do comando: Enfileirado na Dashboard -> Polling pelo ESP32 -> Conclusão."""
    token, locker_id = token_armario_auxiliar(client)
    headers_dash = {"Authorization": f"Bearer {token}"}

    # 1. Heartbeat para ficar online
    client.post(
        "/esp32/lockers/AABBCCDDEE01/estado",
        json={
            "mac_address": "AABBCCDDEE01",
            "porta_fechada": True,
            "trava_aberta": False,
            "estado_maquina": "ESTADO_PADRAO",
            "receber_comando": True,
        },
    )

    # 2. Dashboard enfileira abertura
    resp_abrir = client.post(f"/dashboard/lockers/{locker_id}/comandos/abrir", headers=headers_dash)
    cmd_id = resp_abrir.json()["comando_id"]

    # 3. ESP32 realiza polling de comandos
    r_poll = client.get("/esp32/lockers/AABBCCDDEE01/comandos")
    assert r_poll.status_code == 200
    cmds = r_poll.json()
    assert len(cmds) == 1
    assert cmds[0]["id"] == cmd_id
    assert cmds[0]["estado"] == "Em Execução"

    # 4. ESP32 notifica conclusão com sucesso
    r_conc = client.patch(
        f"/esp32/comandos/{cmd_id}/concluido",
        json={
            "mac_address": "AABBCCDDEE01",
            "comando": "ABRIR_PORTA",
            "status_execucao": "sucesso",
            "mensagem_retorno": "Trava acionada com sucesso.",
        },
    )
    assert r_conc.status_code == 200

    # 5. Dashboard consulta status do comando e constata 'Executado' e 'sucesso'
    r_status = client.get(f"/dashboard/comandos/{cmd_id}", headers=headers_dash)
    assert r_status.status_code == 200
    assert r_status.json()["estado"] == "Executado"
    assert r_status.json()["status_execucao"] == "sucesso"


def test_esp32_envia_log_presencial(client):
    """Testa o recebimento de logs presenciais vindos do ESP32."""
    registrar_armario_auxiliar(client)
    r = client.post(
        "/esp32/logs",
        json={
            "mac_address": "AABBCCDDEE01",
            "evento": "ACESSO_AUTORIZADO",
            "tag_hex": "A1B2C3D4",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "sucesso"

    db = SessaoTeste()
    try:
        log = db.query(models.AccessLog).filter(models.AccessLog.evento == "ACESSO_AUTORIZADO").one()
        assert getattr(log, "origem") == "ESP32"
        assert getattr(log, "tag_uid") == "A1B2C3D4"
    finally:
        db.close()


def test_esp32_reset_de_fabrica(client):
    """Valida o reset de fábrica do ESP32 marcando o armário como desconfigurado."""
    registrar_armario_auxiliar(client)
    r = client.delete("/esp32/lockers/AABBCCDDEE01")
    assert r.status_code == 200
    assert r.json()["status"] == "sucesso"

    db = SessaoTeste()
    try:
        locker = db.query(models.Locker).one()
        assert getattr(locker, "configurado") is False
        assert getattr(locker, "ativo") is False
    finally:
        db.close()


# =============================================================================
# 4. TESTES DE REGRESSÃO DAS CORREÇÕES DE INTEGRAÇÃO ESP32 <-> API
# =============================================================================

def heartbeat_auxiliar(client, mac="AABBCCDDEE01", porta_fechada=True, trava_aberta=False):
    """Envia o heartbeat no mesmo formato do firmware e garante que foi aceito."""
    r = client.post(
        f"/esp32/lockers/{mac}/estado",
        json={
            "mac_address": mac,
            "porta_fechada": porta_fechada,
            "trava_aberta": trava_aberta,
            "estado_maquina": "ESTADO_PADRAO",
            "receber_comando": True,
        },
    )
    assert r.status_code == 200, r.text


def test_heartbeat_atualiza_estado_da_porta(client):
    """O heartbeat com 'receber_comando' grava porta/trava; sem o campo a API responde 422."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}

    r = client.post(
        "/esp32/lockers/AABBCCDDEE01/estado",
        json={"porta_fechada": False, "trava_aberta": False, "estado_maquina": "ESTADO_PADRAO"},
    )
    assert r.status_code == 422

    heartbeat_auxiliar(client, porta_fechada=False)
    estado = client.get(f"/dashboard/lockers/{locker_id}/estado", headers=headers).json()
    assert estado["porta_fechada"] is False
    assert estado["online"] is True


def test_ler_nova_tag_grava_permissao_na_conclusao_do_esp32(client):
    """A permissão é gravada quando o ESP32 conclui o comando, sem depender da Dashboard consultar o status."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}
    heartbeat_auxiliar(client)

    cmd_id = client.post(f"/dashboard/lockers/{locker_id}/comandos/ler-tag", headers=headers).json()["comando_id"]
    client.get("/esp32/lockers/AABBCCDDEE01/comandos")
    r = client.patch(
        f"/esp32/comandos/{cmd_id}/concluido",
        json={
            "mac_address": "AABBCCDDEE01",
            "comando": "LER_NOVA_TAG",
            "status_execucao": "sucesso",
            "tag_hex": "0badcafe",
            "mensagem_retorno": "COMANDO_LER_NOVA_TAG_SUCESSO",
        },
    )
    assert r.status_code == 200, r.text

    tags = client.get(f"/dashboard/lockers/{locker_id}/tags", headers=headers).json()
    assert "0BADCAFE" in [t["tag_hex"] for t in tags]


def test_remover_tag_revoga_permissao_na_conclusao_do_esp32(client):
    """REMOVER_TAG concluído pelo ESP32 remove a permissão do banco imediatamente."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/esp32/lockers/AABBCCDDEE01/tags", json={"uid_hex": "11223344"})
    heartbeat_auxiliar(client)

    cmd_id = client.delete(f"/dashboard/lockers/{locker_id}/tags/11223344", headers=headers).json()["comando_id"]
    client.get("/esp32/lockers/AABBCCDDEE01/comandos")
    r = client.patch(
        f"/esp32/comandos/{cmd_id}/concluido",
        json={"mac_address": "AABBCCDDEE01", "comando": "REMOVER_TAG", "status_execucao": "sucesso"},
    )
    assert r.status_code == 200, r.text

    tags = client.get(f"/dashboard/lockers/{locker_id}/tags", headers=headers).json()
    assert "11223344" not in [t["tag_hex"] for t in tags]


def test_falha_registra_codigo_enviado_pelo_firmware(client):
    """Quando o ESP32 informa um código 'FALHA_*', ele é usado como evento no histórico."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}
    heartbeat_auxiliar(client)

    cmd_id = client.post(f"/dashboard/lockers/{locker_id}/comandos/ler-tag", headers=headers).json()["comando_id"]
    client.get("/esp32/lockers/AABBCCDDEE01/comandos")
    client.patch(
        f"/esp32/comandos/{cmd_id}/concluido",
        json={
            "mac_address": "AABBCCDDEE01",
            "comando": "LER_NOVA_TAG",
            "status_execucao": "falha",
            "tag_hex": "A1B2C3D4",
            "mensagem_retorno": "FALHA_TAG_ADMIN_NAO_PERMITIDA",
        },
    )
    logs = client.get(f"/dashboard/lockers/{locker_id}/logs", headers=headers).json()["logs"]
    assert logs[0]["evento"] == "FALHA_TAG_ADMIN_NAO_PERMITIDA"


def test_esp32_nao_conclui_comando_de_outro_armario(client):
    """Um armário não pode concluir comandos que pertencem a outro armário."""
    token, locker_id = token_armario_auxiliar(client)
    headers = {"Authorization": f"Bearer {token}"}
    registrar_armario_auxiliar(client, mac="AABBCCDDEE02", nome="Armario_02")
    heartbeat_auxiliar(client)

    cmd_id = client.post(f"/dashboard/lockers/{locker_id}/comandos/abrir", headers=headers).json()["comando_id"]
    r = client.patch(
        f"/esp32/comandos/{cmd_id}/concluido",
        json={"mac_address": "AABBCCDDEE02", "comando": "ABRIR_PORTA", "status_execucao": "sucesso"},
    )
    assert r.status_code == 403
