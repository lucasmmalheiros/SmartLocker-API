# Smart Locker API (v3.0.0) - Multiplataforma 🚀

API RESTful para controle, monitoramento e gerenciamento de armários inteligentes (**Smart Lockers**). O sistema atua como a ponte de comunicação e persistência entre o painel web de controle (**Dashboard**) e o microcontrolador do armário físico (**ESP32**).

Projetada com arquitetura portátil e agnóstica de sistema operacional, sendo totalmente compatível com **Windows**, **Linux** e **Termux (Android)**.

---

## 🚀 Tecnologias Utilizadas

* **Python 3.10+** (Compatível com Python 3.12+)
* **FastAPI** (Framework web de alta performance)
* **SQLAlchemy** (ORM para mapeamento relacional)
* **SQLite** (Banco de dados relacional embarcado)
* **Pydantic v2** (Validação de schemas e serialização de dados)
* **Uvicorn** (Servidor ASGI assíncrono)
* **tzdata** (Base de dados de fuso horário IANA para compatibilidade Linux/ARM)
* **Pytest** e **TestClient** (Suíte de testes de integração automatizados)

---

## 🌐 Compatibilidade Multiplataforma (Windows / Linux / Termux)

A API conta com salvaguardas nativas para execução transparente em múltiplos ambientes:

* **Fuso Horário Resiliente (`app/security.py`)**: Carrega nativamente o fuso `America/Sao_Paulo`. Caso a base IANA não esteja presente no SO (comum em contêineres Linux mínimos ou Termux), aplica *fallback* automático transparente para **UTC-3** (Horário de Brasília).
* **Caminho Absoluto do Banco (`app/database.py`)**: O SQLite utiliza ancoragem de caminho absoluto (`pathlib.Path`) a partir da raiz do projeto, impedindo a criação de arquivos `.db` em diretórios incorretos ao iniciar a aplicação fora da pasta raiz.
* **Tolerância a Falhas de Rede (`app/main.py`)**: A detecção de IPs da LAN trata exceções de socket (`socket.gaierror`), prevenindo bloqueios de inicialização no Android/Termux.

---

## 📁 Estrutura do Projeto

```text
SmartLocker-API/
├── app/
│   ├── __init__.py
│   ├── main.py               # Instanciação da API, Middlewares, Lifespan e Banner de IP
│   ├── database.py           # Conexão SQLite (Caminho absoluto) e gerenciador de sessão
│   ├── models.py             # Mapeamento de tabelas SQLAlchemy (ORM)
│   ├── schemas.py            # Schemas Pydantic, DTOs e validadores customizados
│   ├── security.py           # Hashing SHA-256, Tokens Bearer e Fuso Horário com Fallback
│   └── routers/
│       ├── __init__.py
│       ├── dashboard.py      # Endpoints da Dashboard Web (/dashboard/*)
│       └── esp32.py          # Endpoints de integração com Hardware (/esp32/*)
├── tests/
│   └── test_api_consolidada.py # Suíte automatizada de testes de integração
├── smartlocker.db            # Banco SQLite (gerado automaticamente na raiz)
├── requirements.txt          # Dependências do projeto
├── iniciar.bat               # Script de execução rápida para Windows
├── iniciar.sh                # Script de execução rápida para Linux / Termux
└── README.md

```

---

## ⚙️ Instalação e Execução

### 🪟 No Windows (PowerShell / CMD)

#### 1. Criar e Ativar o Ambiente Virtual

* **No PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

```

* **No CMD (Prompt de Comando):**

```cmd
python -m venv .venv
.\.venv\Scripts\activate.bat

```

#### 2. Instalar as Dependências

```cmd
pip install --upgrade pip
pip install -r requirements.txt

```

#### 3. Execução em Primeiro Plano (Interativa)

```cmd
.\iniciar.bat
# ou: uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

```

#### 4. Execução em Segundo Plano (Background)

* **Via Prompt de Comando (CMD):**

```cmd
start /B uvicorn app.main:app --host 0.0.0.0 --port 8000 > app.log 2>&1

```

* **Via PowerShell:**

```powershell
Start-Process -FilePath "uvicorn" -ArgumentList "app.main:app --host 0.0.0.0 --port 8000" -WindowStyle Hidden

```

* **Encerrar o serviço em segundo plano no Windows:**

```cmd
# Identifica o número do processo (PID) ocupando a porta 8000
netstat -ano | findstr :8000

# Encerrar o processo pelo PID encontrado
taskkill /PID <NUMERO_DO_PID> /F

```

---

### 🐧 No Linux

#### 1. Instalação e Configuração

```bash
# Criar e ativar o ambiente virtual
python3 -m venv .venv
source .venv/bin/activate

# Instalar as dependências
pip install --upgrade pip setuptools wheel
pip install -r requirements.txt

# Conceder permissão de execução ao script shell
chmod +x iniciar.sh

```

#### 2. Execução em Primeiro Plano

```bash
./iniciar.sh

```

#### 3. Execução em Segundo Plano (Background)

```bash
nohup ./iniciar.sh > app.log 2>&1 &

```

> Os logs de saída serão gravados no arquivo `app.log` criado na raiz do projeto.

#### 4. Gerenciamento e Encerramento do Processo

```bash
# Verificar os processos do Uvicorn em execução
ps aux | grep uvicorn

# Encerrar a aplicação em segundo plano
pkill -f uvicorn
# Ou encerre diretamente pelo PID:
kill -9 <PID>

```

---

### 📱 No Termux (Android)

Devido às restrições de memória do Android e ao uso de dependências em Rust (como `pydantic-core`), a instalação via compilação tradicional pode falhar. A forma mais estável no Termux é utilizando os binários pré-compilados (*wheels*) mantidos pelo repositório da comunidade **TUR PyPI**.

#### 1. Limpeza de Instalações Anteriores (Opcional)

Se você tentou instalar anteriormente e enfrentou erros de compilação ou dependências do `pkg`:

```bash
deactivate 2>/dev/null
rm -rf .venv
apt --fix-broken install -y

```

#### 2. Criar e Ativar o Ambiente Virtual

```bash
python -m venv .venv
source .venv/bin/activate

```

#### 3. Instalar as Dependências Pré-compiladas

```bash
pip install --upgrade pip setuptools wheel
pip install --extra-index-url https://termux-user-repository.github.io/pypi/ -r requirements.txt

```

> **Nota:** O parâmetro `--extra-index-url [https://termux-user-repository.github.io/pypi/](https://termux-user-repository.github.io/pypi/)` faz o `pip` baixar os arquivos `.whl` pré-compilados diretamente para a arquitetura do Android, evitando falhas de compilação e estouro de memória RAM.

#### 4. Execução e Gerenciamento

```bash
# Dar permissão de execução
chmod +x iniciar.sh

# Executar em primeiro plano
./iniciar.sh

# Executar em segundo plano (background)
nohup ./iniciar.sh > app.log 2>&1 &

# Encerrar o processo no Termux
pkill -f uvicorn

```

---

### 📍 Endereços de Acesso da API

* **Localhost**: [http://127.0.0.1:8000](http://127.0.0.1:8000)
* **Swagger UI**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
* **ReDoc**: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

---

## 🗄️ Arquitetura do Banco de Dados

O banco SQLite (`smartlocker.db`) é inicializado automaticamente no startup da aplicação através do evento de *Lifespan* (`Base.metadata.create_all`).

### Tabelas Principais

1. **`locker`**: Cadastro de armários, estado dos sensores físicos (porta fechada, trava aberta), FSM do ESP32 (`estado_maquina`), carimbo de *heartbeat* e credenciais criptografadas em JSON (`configuracoes`).
2. **`tags`**: Cadastro unificado de cartões e chaveiros RFID/NFC (tipo `USER` ou `ADMIN`).
3. **`tag_locker_permissions`**: Tabela de associação N:N entre TAGs e armários autorizados.
4. **`comandos_pendentes`**: Fila assíncrona FIFO para comunicação Dashboard $\rightarrow$ ESP32.
5. **`access_logs`**: Trilha completa de auditoria histórica de acessos, erros e comandos (origem registrada obrigatoriamente como `ESP32` ou `DASHBOARD`).

---

## 🔐 Criptografia, Segurança e Fuso Horário

* **Proteção de Senhas e Tokens**: Senhas de máquinas e tokens de sessão são armazenados obrigatoriamente como hashes **SHA-256**.
* **Mitigação de Timing Attacks**: A validação de tokens utiliza `secrets.compare_digest` para comparação em tempo constante.
* **Fuso Horário Oficial**: Todas as operações temporais (logs, heartbeats e expiração) utilizam o Horário de Brasília (`America/Sao_Paulo` / UTC-3).

---

## 📡 Visão Geral dos Endpoints

### 🖥️ Painel Web / Dashboard (`/dashboard`)

| Método | Endpoint | Descrição |
| --- | --- | --- |
| `POST` | `/dashboard/lockers` | Autenticação no armário por Nome + Senha. Retorna Token Bearer de sessão. |
| `GET` | `/dashboard/lockers/{id}/estado` | Diagnóstico em tempo real (Online se comunicação <= 90s, sensores, FSM). |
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
| `DELETE` | `/esp32/lockers/{mac_address}/tags/{tag_uid}` | Registra no banco a remoção local de uma TAG via botão físico. |
| `GET` | `/esp32/lockers/{mac_address}/comandos` | Polling de comandos pendentes na fila FIFO (transiciona para `Em Execução`). |
| `PATCH` | `/esp32/comandos/{id}/em-execucao` | Confirmação de recebimento/processamento pelo ESP32. |
| `PATCH` | `/esp32/comandos/{id}/concluido` | Notificação de encerramento do comando com resultado (`sucesso`/`falha`). |
| `POST` | `/esp32/logs` | Envio de logs e eventos de acessos presenciais. |

---

## 🧪 Execução dos Testes Automatizados

Para executar a suíte de testes de integração com o Pytest:

```bash
pytest test_api_consolidada.py -v

```