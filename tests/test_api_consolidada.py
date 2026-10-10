import pytest
import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app import main_api_consolidada as api
from app import models

engine_teste = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
SessaoTeste = sessionmaker(autocommit=False, autoflush=False, bind=engine_teste)

@pytest.fixture(autouse=True)
def banco_em_memoria():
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
    return TestClient(api.app)

def configurar(client, mac="AA:BB:CC:DD:EE:01", senha="senha-forte-123"):
    import os
    os.environ["SMARTLOCKER_ESP32_TOKENS"] = json.dumps({mac: "token-dispositivo-teste"})
    return client.post("/esp32/lockers/configurar-senha", headers={"X-Device-Token":"token-dispositivo-teste"}, json={
        "mac_address": mac, "nome": "Armário teste", "senha_maquina": senha,
        "configuracoes": {"ssid": "wifi-teste"}
    })

def test_configura_armario_sem_gravar_senha_em_texto_puro(client):
    r = configurar(client)
    assert r.status_code == 200, r.text
    db = SessaoTeste()
    try:
        locker = db.query(models.Locker).one()
        auth = locker.configuracoes["dashboard_auth"]
        assert auth["senha_hash"] != "senha-forte-123"
        assert auth["senha_configurada"] is True
    finally:
        db.close()

def test_nao_permite_configurar_senha_duas_vezes(client):
    assert configurar(client).status_code == 200
    assert configurar(client).status_code == 409

def test_senha_correta_emite_token_e_token_acessa_proprio_armario(client):
    assert configurar(client).status_code == 200
    r = client.post("/dashboard/autenticar", json={"mac_address":"AA:BB:CC:DD:EE:01", "senha_maquina":"senha-forte-123"})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    me = client.get("/dashboard/meu-armario", headers={"Authorization":f"Bearer {token}"})
    assert me.status_code == 200, me.text
    assert me.json()["mac_address"] == "AA:BB:CC:DD:EE:01"

def test_senha_incorreta_nao_emite_token(client):
    assert configurar(client).status_code == 200
    r = client.post("/dashboard/autenticar", json={"mac_address":"AA:BB:CC:DD:EE:01", "senha_maquina":"errada"})
    assert r.status_code == 401

def test_token_ausente_ou_invalido_e_rejeitado(client):
    assert configurar(client).status_code == 200
    assert client.get("/dashboard/meu-armario").status_code == 401
    assert client.get("/dashboard/meu-armario", headers={"Authorization":"Bearer falso"}).status_code == 401

def test_token_anterior_e_revogado_ao_autenticar_novamente(client):
    assert configurar(client).status_code == 200
    payload = {"mac_address":"AA:BB:CC:DD:EE:01", "senha_maquina":"senha-forte-123"}
    t1 = client.post("/dashboard/autenticar", json=payload).json()["access_token"]
    t2 = client.post("/dashboard/autenticar", json=payload).json()["access_token"]
    assert t1 != t2
    assert client.get("/dashboard/meu-armario", headers={"Authorization":f"Bearer {t1}"}).status_code == 401
    assert client.get("/dashboard/meu-armario", headers={"Authorization":f"Bearer {t2}"}).status_code == 200

def test_token_de_um_armario_nao_e_emitido_para_outro_mac(client):
    assert configurar(client, mac="AA:BB:CC:DD:EE:01").status_code == 200
    r = client.post("/dashboard/autenticar", json={"mac_address":"AA:BB:CC:DD:EE:02", "senha_maquina":"senha-forte-123"})
    assert r.status_code == 401

def token_armario(client, mac="AA:BB:CC:DD:EE:01", senha="senha-forte-123"):
    assert configurar(client, mac=mac, senha=senha).status_code == 200
    r = client.post("/dashboard/autenticar", json={"mac_address": mac, "senha_maquina": senha})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]

def test_dashboard_tags_exige_token(client):
    assert client.get("/dashboard/tags").status_code == 401
    assert client.get("/dashboard/historico").status_code == 401
    assert client.post("/dashboard/abrir").status_code == 401

def test_dashboard_cadastra_tag_com_permissao_so_no_armario_autenticado(client):
    token = token_armario(client)
    r = client.post("/dashboard/tags", headers={"Authorization": f"Bearer {token}"}, json={"uid":"TAG-ABC"})
    assert r.status_code == 200, r.text
    assert r.json()["locker_id"] == 1
    tags = client.get("/dashboard/tags", headers={"Authorization": f"Bearer {token}"})
    assert tags.status_code == 200
    assert any(t["uid"] == "TAG-ABC" for t in tags.json())

def test_dashboard_abrir_cria_comando_no_armario_do_token(client):
    token = token_armario(client)
    # A presença recente é confirmada pelo endpoint que o firmware consulta a cada 60s.
    assert client.get('/esp32/lockers/AA:BB:CC:DD:EE:01/tags', headers={
        'Authorization': 'Bearer token-dispositivo-teste'
    }).status_code == 200
    r = client.post("/dashboard/abrir", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    assert r.json()["locker_id"] == 1
    db = SessaoTeste()
    try:
        cmd = db.query(models.ComandoPendente).one()
        assert cmd.locker_id == 1 and cmd.comando == "ABRIR_PORTA" and cmd.status == "PENDENTE"
    finally:
        db.close()

def test_dashboard_historico_nao_exige_id_de_armario_fornecido_pelo_cliente(client):
    token = token_armario(client)
    headers = {"Authorization": f"Bearer {token}"}
    r = client.get("/dashboard/historico?locker_id=999", headers=headers)
    assert r.status_code == 200
    assert r.json() == []

def test_rotas_legadas_de_gerenciamento_ficam_desativadas(client):
    assert client.get('/lockers').status_code == 410
    assert client.get('/tags').status_code == 410
    assert client.get('/access-logs').status_code == 410


def test_rotas_esp32_exigem_token_individual(client):
    import os, json
    mac = 'AA:BB:CC:DD:EE:01'
    os.environ['SMARTLOCKER_ESP32_TOKENS'] = json.dumps({mac: 'token-dispositivo-teste'})
    assert client.get(f'/esp32/lockers/{mac}/comandos').status_code == 401
    r = client.get(f'/esp32/lockers/{mac}/comandos', headers={
        'X-Device-MAC': mac, 'X-Device-Token': 'token-dispositivo-teste'
    })
    # A credencial está válida; sem registro do armário, o resultado esperado é 404.
    assert r.status_code == 404


def test_esp32_nao_pode_registrar_outro_mac_usando_token_alheio(client):
    import os, json
    mac_autenticado = 'AA:BB:CC:DD:EE:01'
    mac_alvo = 'AA:BB:CC:DD:EE:02'
    os.environ['SMARTLOCKER_ESP32_TOKENS'] = json.dumps({mac_autenticado: 'token-dispositivo-teste'})
    r = client.post('/esp32/lockers', headers={
        'X-Device-MAC': mac_autenticado, 'X-Device-Token': 'token-dispositivo-teste'
    }, json={'mac_address': mac_alvo, 'nome': 'Armário alvo', 'configuracoes': {}})
    assert r.status_code == 403


def test_esp32_nao_pode_registrar_evento_em_outro_mac(client):
    import os, json
    mac_autenticado = 'AA:BB:CC:DD:EE:01'
    mac_alvo = 'AA:BB:CC:DD:EE:02'
    os.environ['SMARTLOCKER_ESP32_TOKENS'] = json.dumps({mac_autenticado: 'token-dispositivo-teste'})
    r = client.post('/esp32/logs', headers={
        'X-Device-MAC': mac_autenticado, 'X-Device-Token': 'token-dispositivo-teste'
    }, json={'mac_address': mac_alvo, 'evento': 'PORTA_ABERTA'})
    assert r.status_code == 403


def test_firmware_consegue_sincronizar_tags_com_bearer_e_formato_esperado(client):
    token = token_armario(client)
    # Cadastra uma USER autorizada para o armário e consulta como o firmware atual.
    headers_dash = {"Authorization": f"Bearer {token}"}
    assert client.post('/dashboard/tags', headers=headers_dash, json={"uid":"A1B2C3D4"}).status_code == 200
    r = client.get('/esp32/lockers/AA:BB:CC:DD:EE:01/tags', headers={
        'Authorization': 'Bearer token-dispositivo-teste'
    })
    assert r.status_code == 200, r.text
    assert "tags" in r.json()
    assert any(item["uid"] == "A1B2C3D4" for item in r.json()["tags"])


def test_comando_remoto_expirado_nao_e_entregue_ao_esp32(client):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    token = token_armario(client)
    assert client.get('/esp32/lockers/AA:BB:CC:DD:EE:01/tags', headers={
        'Authorization': 'Bearer token-dispositivo-teste'
    }).status_code == 200
    r = client.post('/dashboard/abrir', headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    db = SessaoTeste()
    try:
        cmd = db.query(models.ComandoPendente).one()
        cmd.data_criacao = datetime.now(ZoneInfo("America/Sao_Paulo")).replace(tzinfo=None) - timedelta(minutes=2)
        db.commit()
    finally:
        db.close()
    r = client.get('/esp32/lockers/AA:BB:CC:DD:EE:01/comandos', headers={
        'Authorization': 'Bearer token-dispositivo-teste'
    })
    assert r.status_code == 200, r.text
    assert r.json() == []
    db = SessaoTeste()
    try:
        cmd = db.query(models.ComandoPendente).one()
        assert cmd.status == 'EXPIRADO'
    finally:
        db.close()


def test_esp32_desativado_nao_e_reativado_automaticamente(client):
    mac = 'AA:BB:CC:DD:EE:01'
    token = token_armario(client, mac=mac)
    db = SessaoTeste()
    try:
        locker = db.query(models.Locker).one()
        locker.ativo = False
        db.commit()
    finally:
        db.close()
    import os
    os.environ['SMARTLOCKER_ESP32_TOKENS'] = json.dumps({mac: 'token-dispositivo-teste'})
    r = client.post('/esp32/lockers', headers={
        'X-Device-MAC': mac,
        'Authorization': 'Bearer token-dispositivo-teste'
    }, json={'mac_address': mac, 'nome': 'Armário teste', 'configuracoes': {}})
    assert r.status_code == 409, r.text


def test_dashboard_nao_enfileira_abertura_sem_sinal_recente_do_esp32(client):
    token = token_armario(client)
    r = client.post('/dashboard/abrir', headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 409
    db = SessaoTeste()
    try:
        assert db.query(models.ComandoPendente).count() == 0
    finally:
        db.close()
