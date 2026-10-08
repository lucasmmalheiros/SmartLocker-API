# Smart Locker API

API REST desenvolvida em Python para o sistema **Smart Locker**, responsável pelo gerenciamento das TAGs NFC, controle do estado do armário e registro dos eventos de acesso.

## Tecnologias

- Python 3.14+
- FastAPI
- SQLAlchemy
- SQLite
- Pydantic
- Uvicorn

## Estrutura do projeto

```text
SmartLocker_API/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── database.py
│   ├── models.py
│   └── schemas.py
├── .gitignore
├── requirements.txt
└── README.md
```

## Instalação

### 1. Clonar o projeto

```bash
git clone URL_DO_REPOSITORIO
cd SmartLocker_API
```

### 2. Criar o ambiente virtual

Windows:

```bash
python -m venv .venv
```

### 3. Ativar o ambiente virtual

No Windows CMD:

```cmd
.venv\Scripts\activate
```

### 4. Instalar as dependências

```bash
pip install -r requirements.txt
```

## Executando a API

Com o ambiente virtual ativado:

```bash
python -m uvicorn app.main:app --reload
```

A API ficará disponível em:

```text
http://127.0.0.1:8000
```

## Documentação

O FastAPI disponibiliza documentação interativa automaticamente.

Swagger:

```text
http://127.0.0.1:8000/docs
```

OpenAPI:

```text
http://127.0.0.1:8000/openapi.json
```

O Swagger é a principal referência para consultar os endpoints, parâmetros, corpos das requisições e respostas.

---

# Guia para o Dashboard

Esta seção é destinada principalmente aos integrantes responsáveis pelo desenvolvimento do **Dashboard**.

O Dashboard deve consumir esta API através dos endpoints abaixo. Não é necessário acessar diretamente o banco de dados SQLite.

## Visão geral das funções

```text
Dashboard
│
├── TAGs
│   ├── Listar TAGs
│   ├── Cadastrar TAG
│   ├── Consultar TAG
│   ├── Desativar TAG
│   └── Reativar TAG
│
├── Acesso
│   └── Verificar TAG
│
├── Locker
│   ├── Consultar estado
│   └── Atualizar estado
│
└── Logs
    └── Consultar eventos e acessos
```

## Tabela de integração

| Função no Dashboard | Método | Endpoint |
|---|---|---|
| Listar TAGs | `GET` | `/tags` |
| Cadastrar TAG | `POST` | `/tags` |
| Consultar TAG | `GET` | `/tags/{uid}` |
| Desativar TAG | `PATCH` | `/tags/{uid}/desativar` |
| Reativar TAG | `PATCH` | `/tags/{uid}/reativar` |
| Verificar acesso | `POST` | `/access` |
| Listar logs | `GET` | `/access-logs` |
| Registrar log | `POST` | `/access-logs` |
| Criar Locker | `POST` | `/locker` |
| Consultar Locker | `GET` | `/locker` |
| Atualizar Locker | `PATCH` | `/locker` |
| Registrar evento físico | `POST` | `/locker/events` |

---

# 1. Tela de TAGs

A tela de gerenciamento de TAGs pode utilizar os seguintes endpoints.

### Listar TAGs

```http
GET /tags
```

Retorna todas as TAGs cadastradas.

Exemplo de retorno:

```json
[
  {
    "id": 1,
    "uid": "112233445566",
    "tipo": "USER",
    "ativa": true
  }
]
```

O Dashboard pode utilizar esses dados para montar uma tabela contendo:

- UID
- Tipo
- Status
- Ações

### Cadastrar TAG

```http
POST /tags
```

Corpo:

```json
{
  "uid": "112233445566",
  "tipo": "USER"
}
```

Tipos disponíveis:

```text
USER
ADMIN
```

Se a TAG já estiver cadastrada, a API retorna:

```text
400 - TAG já cadastrada
```

Ao cadastrar uma TAG, a API também registra automaticamente o evento:

```text
TAG_CADASTRADA
```

### Consultar TAG

```http
GET /tags/{uid}
```

Exemplo:

```http
GET /tags/112233445566
```

### Desativar TAG

```http
PATCH /tags/{uid}/desativar
```

Exemplo:

```http
PATCH /tags/112233445566/desativar
```

A TAG continua cadastrada no banco, mas deixa de ser autorizada.

O evento `TAG_DESATIVADA` é registrado automaticamente.

### Reativar TAG

```http
PATCH /tags/{uid}/reativar
```

Exemplo:

```http
PATCH /tags/112233445566/reativar
```

A TAG volta a ser considerada ativa.

O evento `TAG_REATIVADA` é registrado automaticamente.

---

# 2. Verificação de acesso

Endpoint:

```http
POST /access
```

Corpo:

```json
{
  "tag_uid": "112233445566"
}
```

## TAG autorizada

Retorno:

```json
{
  "autorizado": true,
  "evento": "ACESSO_AUTORIZADO",
  "motivo": "TAG_AUTORIZADA"
}
```

## TAG desativada

Retorno:

```json
{
  "autorizado": false,
  "evento": "ACESSO_NEGADO",
  "motivo": "TAG_DESATIVADA"
}
```

## TAG não cadastrada

Retorno:

```json
{
  "autorizado": false,
  "evento": "ACESSO_NEGADO",
  "motivo": "TAG_NAO_CADASTRADA"
}
```

O Dashboard pode utilizar `autorizado` para determinar visualmente se o acesso foi permitido ou negado.

A API também registra automaticamente o resultado no histórico de logs.

---

# 3. Tela do Locker

O Dashboard pode utilizar `/locker` para mostrar o estado atual do armário.

## Consultar estado

```http
GET /locker
```

Exemplo de retorno:

```json
{
  "id": 1,
  "nome": "Smart Locker 01",
  "porta_fechada": true,
  "trava_aberta": false
}
```

Interpretação:

```text
porta_fechada = true
→ Porta fechada

porta_fechada = false
→ Porta aberta

trava_aberta = true
→ Trava aberta

trava_aberta = false
→ Trava fechada
```

## Atualizar estado

```http
PATCH /locker
```

Corpo:

```json
{
  "porta_fechada": false,
  "trava_aberta": true
}
```

A API compara o estado anterior com o novo estado e registra automaticamente os eventos que mudaram.

Por exemplo:

```text
PORTA_ABERTA
TRAVA_ABERTA
```

---

# 4. Eventos do Locker

Endpoint:

```http
POST /locker/events
```

Esse endpoint pode ser utilizado para registrar eventos físicos recebidos do ESP32.

Eventos disponíveis:

```text
PORTA_ABERTA
PORTA_FECHADA
TRAVA_ABERTA
TRAVA_FECHADA
```

Exemplo:

```json
{
  "evento": "PORTA_ABERTA"
}
```

A API atualiza o estado correspondente do Locker e registra o evento no histórico.

---

# 5. Tela de Logs / Histórico

Endpoint:

```http
GET /access-logs
```

Retorna todos os eventos registrados pela API.

Exemplo:

```json
[
  {
    "id": 1,
    "tag_uid": "112233445566",
    "evento": "ACESSO_AUTORIZADO",
    "data_hora": "2026-10-08T11:27:25.488471"
  },
  {
    "id": 2,
    "tag_uid": null,
    "evento": "PORTA_ABERTA",
    "data_hora": "2026-10-08T11:30:00"
  }
]
```

O Dashboard pode utilizar essa informação para criar uma tela de:

- Histórico de acessos;
- Histórico de eventos;
- TAG utilizada;
- Tipo de evento;
- Data e hora.

Quando `tag_uid` for `null`, significa que o evento não está associado diretamente a uma TAG, como eventos físicos da porta ou da trava.

---

# 6. Fluxo recomendado do Dashboard

Um fluxo possível para o Dashboard é:

```text
                    ┌─────────────────┐
                    │    Dashboard    │
                    └────────┬────────┘
                             │
              ┌──────────────┼──────────────┐
              │              │              │
              ▼              ▼              ▼
           TAGs           Locker          Logs
              │              │              │
              ▼              ▼              ▼
          /tags           /locker      /access-logs
              │              │
              ▼              ▼
        Gerenciar       Ver estado
          TAGs          do armário
              │
              ▼
           /access
        Verificar acesso
```

## Exemplo de fluxo de uma TAG

```text
1. Dashboard cadastra TAG
          ↓
   POST /tags
          ↓
2. TAG aparece na lista
          ↓
   GET /tags
          ↓
3. Usuário pode desativar
          ↓
   PATCH /tags/{uid}/desativar
          ↓
4. TAG não consegue mais acessar
          ↓
   POST /access
          ↓
5. API retorna ACESSO_NEGADO
```

---

# 7. Relação entre ESP32, API e Dashboard

O sistema possui três partes principais:

```text
┌─────────────┐
│    ESP32    │
│             │
│ NFC / Porta │
│    Trava    │
└──────┬──────┘
       │
       │ Wi-Fi / HTTP
       ▼
┌─────────────┐
│     API     │
│   FastAPI   │
│             │
│ SQLite      │
└──────┬──────┘
       │
       │ HTTP
       ▼
┌─────────────┐
│  Dashboard  │
│             │
│ Interface   │
│   Web       │
└─────────────┘
```

### ESP32

Responsável pelo hardware:

- Leitura das TAGs NFC;
- Controle da trava;
- Sensor de porta;
- Comunicação Wi-Fi;
- Envio de eventos para a API.

### API

Responsável pela lógica e armazenamento:

- TAGs;
- Autorização de acesso;
- Estado do Locker;
- Logs;
- Eventos.

### Dashboard

Responsável pela interface visual:

- Visualizar TAGs;
- Cadastrar TAGs;
- Ativar/desativar TAGs;
- Visualizar o estado do Locker;
- Visualizar histórico;
- Consumir os dados fornecidos pela API.

---

# 8. Importante para a integração

O Dashboard **não deve acessar diretamente o arquivo `smartlocker.db`**.

Toda comunicação deve ser feita através da API:

```text
Dashboard → HTTP → API → SQLite
```

Para desenvolvimento local, a API normalmente estará em:

```text
http://127.0.0.1:8000
```

Assim, por exemplo:

```text
GET http://127.0.0.1:8000/tags
```

Quando a API estiver hospedada em um servidor, o endereço base será alterado.

A documentação Swagger em `/docs` deve ser utilizada para conferir os endpoints disponíveis.

---

## Banco de dados

O projeto utiliza **SQLite**.

O arquivo `smartlocker.db` é criado automaticamente quando a API é executada pela primeira vez.

O banco de dados não deve ser enviado ao GitHub, pois está incluído no `.gitignore`.

A API possui três tabelas principais:

### `tags`

Armazena as TAGs cadastradas.

| Campo | Descrição |
|---|---|
| `id` | Identificador da TAG |
| `uid` | UID da TAG NFC |
| `tipo` | `USER` ou `ADMIN` |
| `ativa` | Define se a TAG está ativa |

### `locker`

Armazena o estado do armário.

| Campo | Descrição |
|---|---|
| `id` | Identificador do Locker |
| `nome` | Nome do Locker |
| `porta_fechada` | Estado da porta |
| `trava_aberta` | Estado da trava |

### `access_logs`

Armazena os eventos do sistema.

| Campo | Descrição |
|---|---|
| `id` | Identificador do evento |
| `tag_uid` | UID da TAG relacionada, quando existir |
| `evento` | Tipo do evento |
| `data_hora` | Data e hora do evento |

---

# Eventos disponíveis

Os eventos utilizados pela API são:

```text
ACESSO_AUTORIZADO
ACESSO_NEGADO
PORTA_ABERTA
PORTA_FECHADA
TRAVA_ABERTA
TRAVA_FECHADA
TAG_CADASTRADA
TAG_DESATIVADA
TAG_REATIVADA
```

---

# Desenvolvimento

Este projeto corresponde à **API** do sistema Smart Locker.

O Dashboard é desenvolvido separadamente e deve utilizar os endpoints descritos neste README.

## Licença

Projeto acadêmico desenvolvido para o sistema **Smart Locker**.
