# Smart Locker API (v3.0.0)

API RESTful para controle, monitoramento e gerenciamento de armários inteligentes (**Smart Lockers**). O sistema atua como a ponte de comunicação e persistência entre o painel web de controle (**Dashboard**) e o microcontrolador do armário físico (**ESP32**).

---

## 🚀 Tecnologias Utilizadas

- **Python 3.12+**
- **FastAPI** (Framework web de alta performance)
- **SQLAlchemy** (ORM para mapeamento relacional)
- **SQLite** (Banco de dados relacional embarcado)
- **Pydantic v2** (Validação de schemas e serialização de dados)
- **Uvicorn** (Servidor ASGI)
- **Pytest** e **TestClient** (Suíte de testes de integração automatizados)

---

## 📁 Estrutura do Projeto

```text
SmartLocker-API/
├── app/
│   ├── __init__.py
│   ├── main.py               # Instanciação da API, Middlewares, Lifespan e Rotas
│   ├── database.py           # Conexão SQLite e gerenciador de sessão (get_db)
│   ├── models.py             # Mapeamento de tabelas SQLAlchemy (ORM)
│   ├── schemas.py            # Schemas Pydantic, DTOs e validadores customizados
│   ├── security.py           # Utilitários de Hash SHA-256, Tokens Bearer e Fuso Horário
│   └── routers/
│       ├── __init__.py
│       ├── dashboard.py      # Endpoints da Dashboard Web (/dashboard/*)
│       └── esp32.py          # Endpoints de integração com Hardware (/esp32/*)
├── tests/
│   └── test_api_consolidada.py # Suíte automatizada de testes de integração (100% Passing)
├── smartlocker.db            # Banco SQLite (gerado automaticamente no startup)
├── requirements.txt
└── README.md

```

---

## ⚙️ Instalação e Execução

### 1. Configurar o Ambiente Virtual (Windows PowerShell)

```powershell
# Criação do ambiente virtual
python -m venv .venv

# Ativação do ambiente virtual  ao PowerShell
.\.venv\Scripts\Activate.ps1

# Ativação do ambiente virtual ao CMD 
.\.venv\Scripts\activate.bat

# Atualização do pip e instalação das dependências
python -m pip install --upgrade pip
pip install -r requirements.txt

```

### 2. Executar a Aplicação

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

```

A API estará disponível nos seguintes endereços:

* **API Root**: `http://127.0.0.1:8000`
* **Swagger UI (Documentação Interativa)**: `http://127.0.0.1:8000/docs`
* **ReDoc**: `http://127.0.0.1:8000/redoc`

---

## 🗄️ Arquitetura do Banco de Dados

O banco SQLite (`smartlocker.db`) é inicializado automaticamente no startup da aplicação através do evento de *Lifespan* (`Base.metadata.create_all`).

### Tabelas Principais

1. **`locker`**: Cadastro de armários, estado dos sensores físicos (porta fechada, trava aberta), FSM do ESP32 (`estado_maquina`), carimbo de *heartbeat* e credenciais criptografadas em JSON (`configuracoes`).
2. **`tags`**: Cadastro unificado de cartões e chaveiros RFID/NFC (tipo `USER` ou `ADMIN`).
3. **`tag_locker_permissions`**: Tabela de associação N:N entre TAGs e armários autorizados.
4. **`comandos_pendentes`**: Fila assíncrona FIFO para comunicação Dashboard $\rightarrow$ ESP32.
5. **`access_logs`**: Trilha completa de auditoria histórica de acessos, erros e comandos (origem registrada obrigatoriamente como `ESP32` ou `DASHBOARD`).

> **Nota de Arquitetura:** A antiga tabela `leituras_temporarias` foi descontinuada. O processo de captura de novas TAGs (`LER_NOVA_TAG`) utiliza de forma atômica a coluna `tag_hex` da própria tabela `comandos_pendentes`.

---

## 🔐 Criptografia, Segurança e Fuso Horário

* **Proteção de Senhas e Tokens**: Senhas de máquinas e tokens de sessão são armazenados obrigatoriamente como hashes **SHA-256**.
* **Mitigação de Timing Attacks**: A validação de tokens utiliza `secrets.compare_digest` para garantir comparação em tempo constante.
* **Fuso Horário Oficial**: Todas as operações temporais (logs, heartbeats e expiração de conexões) utilizam explicitamente o fuso horário de Brasília (`America/Sao_Paulo` - UTC-3).

---

## 📡 Visão Geral dos Endpoints

### 🖥️ Painel Web / Dashboard (`/dashboard`)

| Método | Endpoint | Descrição |
| --- | --- | --- |
| `POST` | `/dashboard/lockers` | Autenticação no armário por Nome + Senha. Retorna Token Bearer de sessão. |
| `GET` | `/dashboard/lockers/{id}/estado` | Diagnóstico em tempo real (Online se comunicação $\le 90\text{s}$, sensores, FSM). |
| `GET` | `/dashboard/lockers/{id}/logs` | Polling Delta do histórico de auditoria (suporta `ultimo_log_id`). |
| `GET` | `/dashboard/lockers/{id}/tags` | Lista todas as TAGs ativas com permissão e a TAG Mestre. |
| `POST` | `/dashboard/lockers/{id}/tags` | Enfileira inclusão manual de TAG (`ADICIONAR_TAG`). |
| `DELETE` | `/dashboard/lockers/{id}/tags/{uid}` | Enfileira revogação de acesso de TAG (`REMOVER_TAG`). |
| `POST` | `/dashboard/lockers/{id}/comandos/ler-tag` | Enfileira leitura física de TAG pelo leitor do ESP32 (`LER_NOVA_TAG`). |
| `POST` | `/dashboard/lockers/{id}/comandos/abrir` | Enfileira abertura remota do solenoide (`ABRIR_PORTA`). |
| `GET` | `/dashboard/comandos/{comando_id}` | Consulta o status e resultado de um comando enfileirado. |

### 🤖 Hardware ESP32 (`/esp32`)

| Método | Endpoint | Descrição |
| --- | --- | --- |
| `POST` | `/esp32/lockers` | Provisionamento inicial via Bluetooth (registra MAC, hashes e TAG Mestre). |
| `DELETE` | `/esp32/lockers/{mac_address}` | Reset de fábrica presencial do microcontrolador. |
| `POST` | `/esp32/lockers/{mac_address}/estado` | *Heartbeat* e sincronização periódica de sensores e da FSM. |
| `POST` | `/esp32/lockers/{mac_address}/tags` | Registra no banco central uma TAG cadastrada via botão físico. |
| `DELETE` | `/esp32/lockers/{mac_address}/tags/{uid}` | Registra no banco a remoção local de uma TAG via botão físico. |
| `GET` | `/esp32/lockers/{mac_address}/comandos` | Polling de comandos pendentes na fila FIFO (transiciona para `Em Execução`). |
| `PATCH` | `/esp32/comandos/{id}/em-execucao` | Confirmação de recebimento/processamento pelo ESP32. |
| `PATCH` | `/esp32/comandos/{id}/concluido` | Notificação de encerramento do comando com resultado (`sucesso`/`falha`). |
| `POST` | `/esp32/logs` | Envio de logs e eventos de acessos presenciais. |

---

## 🧪 Execução dos Testes Automatizados

A suíte de testes de integração utiliza um banco de dados SQLite isolado em memória (`StaticPool`) com simulação completa do ciclo de vida das requisições via `TestClient`.

Para rodar todos os testes com relatório detalhado:

```powershell
pytest test_api_consolidada.py -v

```

### Cobertura dos Testes

1. ✅ Hash de senha SHA-256 no provisionamento.
2. ✅ Emissão e validação de Token Bearer.
3. ✅ Rejeição de login com credenciais inválidas.
4. ✅ Bloqueio de requisições sem token ou com token malformado.
5. ✅ Revogação automática de tokens em novos logins (sessão única).
6. ✅ Isolamento estrito de acesso entre armários distintos (HTTP 403).
7. ✅ Enfileiramento e sincronização de TAGs via Dashboard.
8. ✅ Enfileiramento do comando de abertura de porta.
9. ✅ Bloqueio de comandos para armários offline ($> 90\text{s}$ sem heartbeat).
10. ✅ Ciclo de vida completo do comando (Polling $\rightarrow$ Execução $\rightarrow$ Conclusão no ESP32).
11. ✅ Recebimento e persistência de logs presenciais do hardware.
12. ✅ Reset de fábrica do ESP32 e desativação cadastral.
