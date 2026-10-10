# SmartLocker API

API REST do projeto **Smart Locker**, responsável pela autenticação do Dashboard, gerenciamento de permissões de TAGs NFC, registro de eventos e comunicação entre a API e os dispositivos ESP32.

> **Estado da integração:** a API possui endpoints para enfileirar e confirmar comandos remotos, mas o firmware ESP32 ainda precisa implementar a consulta, execução e confirmação desses comandos para que a abertura remota funcione de ponta a ponta. A estrutura real do banco também precisa estar alinhada às models antes da implantação.

## Tecnologias

- Python 3.14+
- FastAPI
- SQLAlchemy
- SQLite
- Pydantic
- Uvicorn
- Pytest para testes

## Estrutura esperada

```text
SmartLocker_API/
├── app/
│   ├── __init__.py
│   ├── main.py                         # módulo principal atual do projeto
│   ├── main_api_consolidada.py         # versão consolidada, se mantida separada
│   ├── database.py
│   ├── models.py
│   └── schemas.py
├── tests/
│   └── test_api_consolidada.py
├── .gitignore
├── requirements.txt
└── README.md
```

Os nomes dos arquivos podem variar conforme a etapa de integração. Se a versão consolidada estiver em `app/main_api_consolidada.py`, use esse módulo nos comandos abaixo. Não substitua o `main.py` original até confirmar a compatibilidade com o schema do banco usado pelo projeto.

## Instalação no Windows

Abra o terminal na pasta do projeto:

```cmd
cd C:\SmartLocker_API
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

Se o projeto ainda não tiver um `requirements.txt` atualizado, as dependências diretas usadas pela API incluem FastAPI, Uvicorn, SQLAlchemy e Pydantic. Para executar os testes, instale também `pytest` e `httpx`.

## Configuração de credenciais do ESP32

Cada ESP32 deve possuir um token próprio. Configure a variável de ambiente `SMARTLOCKER_ESP32_TOKENS` como um objeto JSON que associe o MAC do dispositivo ao token correspondente.

Exemplo apenas ilustrativo no CMD do Windows:

```cmd
set SMARTLOCKER_ESP32_TOKENS={"AA:BB:CC:DD:EE:01":"SUBSTITUA_POR_UM_TOKEN_FORTE"}
```

No PowerShell, a forma equivalente é:

```powershell
$env:SMARTLOCKER_ESP32_TOKENS='{"AA:BB:CC:DD:EE:01":"SUBSTITUA_POR_UM_TOKEN_FORTE"}'
```

Substitua o MAC e o token pelos valores reais. Não publique tokens, senhas, arquivos `.env` ou credenciais no GitHub. O middleware aceita o token do dispositivo no cabeçalho `X-Device-Token` ou como `Authorization: Bearer <token>`. Algumas rotas sem MAC no caminho também precisam receber `X-Device-MAC`.

## Banco de dados

A conexão SQLite padrão está configurada em `app/database.py` para usar `smartlocker.db` no diretório de execução.

**A API consolidada não cria automaticamente as tabelas ao ser importada.** O banco deve ser preparado por meio do processo de inicialização/migração definido pela equipe responsável. Não apague, recrie ou altere o banco de dados existente como parte da inicialização da API.

As models atuais representam, entre outras, as seguintes tabelas:

- `locker`: dados e estado dos armários;
- `tags`: cadastro global das TAGs NFC;
- `tag_locker_permissions`: autorização de TAGs por armário;
- `access_logs`: eventos e histórico;
- `comandos_pendentes`: fila de comandos destinados ao ESP32;
- `leituras_temporarias`: leituras temporárias de TAG.

A compatibilidade entre essas models e o schema instalado precisa ser confirmada antes da implantação. As migrações e alterações no banco devem ser coordenadas com a pessoa responsável pelo banco.

## Executar a API

Com o ambiente virtual ativado e as variáveis de ambiente configuradas, execute **apenas o módulo que foi escolhido para integração**.

Se o módulo consolidado estiver em `app/main_api_consolidada.py`:

```cmd
python -m uvicorn app.main_api_consolidada:app --reload
```

Se a equipe já validou e colocou a versão aprovada em `app/main.py`, o comando usual é:

```cmd
python -m uvicorn app.main:app --reload
```

A API fica normalmente disponível em `http://127.0.0.1:8000`. A documentação interativa do FastAPI fica em `http://127.0.0.1:8000/docs`, e o schema OpenAPI em `http://127.0.0.1:8000/openapi.json`.

Não execute o servidor contra um banco de produção ou compartilhado sem confirmar antes as credenciais e a compatibilidade do schema.

## Autenticação do Dashboard

O fluxo atual usa uma senha por armário, configurada inicialmente pelo dispositivo, e um token Bearer para as chamadas seguintes do Dashboard. Não há, nesta versão, contas individuais de usuários nem compartilhamento de acesso entre usuários.

### 1. Configurar a senha do armário

`POST /esp32/lockers/configurar-senha`

A requisição deve ser autenticada com o token individual do ESP32. O corpo segue o schema `ConfigurarSenhaArmario`, definido em `app/schemas.py`. Consulte `/docs` para os campos exatos da versão instalada. A senha não deve ser enviada por canais públicos.

### 2. Autenticar o Dashboard

`POST /dashboard/autenticar`

Envie o MAC do armário e a senha configurada. Em caso de sucesso, a resposta contém `access_token`, `token_type` (`bearer`) e `locker_id`.

### 3. Usar o token

Envie o token nas rotas protegidas do Dashboard:

```http
Authorization: Bearer SEU_ACCESS_TOKEN
```

O token é associado a um armário ativo. Se a autenticação falhar, verifique o MAC, a senha, o estado do armário e a configuração inicial.

## Endpoints do Dashboard

As rotas abaixo pertencem ao contrato autenticado do Dashboard:

| Função | Método | Endpoint |
|---|---|---|
| Autenticar no Dashboard | `POST` | `/dashboard/autenticar` |
| Consultar o armário autenticado | `GET` | `/dashboard/meu-armario` |
| Listar TAGs visíveis/autorizadas no armário | `GET` | `/dashboard/tags` |
| Autorizar/cadastrar TAG no armário | `POST` | `/dashboard/tags` |
| Remover a autorização de uma TAG do armário | `DELETE` | `/dashboard/tags/{uid}` |
| Consultar histórico do armário | `GET` | `/dashboard/historico` |
| Solicitar abertura remota | `POST` | `/dashboard/abrir` |

Todas as rotas acima, exceto `POST /dashboard/autenticar`, exigem o token Bearer do Dashboard. O endpoint `/dashboard/historico` aceita o parâmetro opcional `limite` (padrão 100, mínimo 1 e máximo 1000).

A rota `POST /dashboard/tags` autoriza uma TAG para o armário autenticado. Uma TAG `ADMIN` global não pode ser removida pela rota de remoção do Dashboard.

### Abertura remota: limitações e segurança

`POST /dashboard/abrir` não aciona diretamente a trava pela rede. Ele cria um comando pendente apenas quando:

- o ESP32 comunicou-se recentemente com a API;
- a porta está registrada como fechada;
- a trava não está registrada como aberta;
- o armário está ativo.

Os comandos expiram após 30 segundos. O ESP32 ainda precisa consultar a fila, validar a validade do comando, executá-lo e enviar a confirmação. Se a comunicação falhar, a API deve bloquear a solicitação em vez de presumir que a abertura ocorreu.

## Integração com o ESP32

As rotas `/esp32/*` são destinadas ao dispositivo e exigem o token individual configurado em `SMARTLOCKER_ESP32_TOKENS`, exceto a rota de configuração inicial, que valida essa mesma credencial dentro do endpoint.

Endpoints principais implementados na API:

| Função | Método | Endpoint |
|---|---|---|
| Configurar senha inicial do armário | `POST` | `/esp32/lockers/configurar-senha` |
| Registrar/vincular armário pelo ESP32 | `POST` | `/esp32/lockers` |
| Desvincular armário | `DELETE` | `/esp32/lockers/{mac_address}` |
| Sincronizar/listar TAGs do dispositivo | `GET` | `/esp32/lockers/{mac_address}/tags` |
| Enviar/sincronizar TAG | `POST` | `/esp32/lockers/{mac_address}/tags` |
| Remover TAG do dispositivo | `DELETE` | `/esp32/lockers/{mac_address}/tags/{uid}` |
| Atualizar estado da porta/trava | `POST` | `/esp32/lockers/{mac_address}/estado` |
| Consultar comandos pendentes | `GET` | `/esp32/lockers/{mac_address}/comandos/pendentes` |
| Confirmar conclusão de comando | `PATCH` | `/esp32/comandos/{comando_id}/concluido` |
| Registrar log enviado pelo ESP32 | `POST` | `/esp32/logs` |
| Enviar leitura temporária de TAG | `POST` | `/esp32/lockers/{mac_address}/leitura-temp` |

O endpoint de sincronização de TAGs retorna um objeto com a propriedade `tags`, contendo os dados de TAG esperados pelo firmware, incluindo `uid`, `tipo` e `ativa`.

Os contratos exatos de corpo e resposta devem ser consultados no Swagger da versão executada. A implementação do firmware precisa usar os métodos, caminhos e cabeçalhos descritos no contrato atual da API.

## Rotas legadas

As rotas globais antigas de gerenciamento, como `/tags`, `/access`, `/access-logs`, `/locker`, `/lockers` e `/comandos`, são bloqueadas pelo middleware de compatibilidade e retornam `410 Gone` quando acessadas fora dos grupos `/dashboard` e `/esp32`.

O Dashboard deve usar as rotas autenticadas `/dashboard/*`; o ESP32 deve usar as rotas `/esp32/*`. Não utilize os endpoints legados para contornar o escopo de autorização por armário.

## Testes

Os testes consolidados devem usar SQLite em memória e não devem alterar o arquivo real `smartlocker.db`.

Para executar a suíte consolidada:

```cmd
python -m pytest tests\test_api_consolidada.py -q
```

A suíte validada anteriormente apresentou **19 testes aprovados**. Execute os testes novamente após mudanças no código, nos schemas ou nas dependências. Um aviso de depreciação emitido pelo Starlette/httpx não significa, por si só, que os testes falharam.

## GitHub e arquivos que não devem ser publicados

Não envie ao repositório:

- `.venv/`;
- `__pycache__/`, `*.pyc` e `.pytest_cache/`;
- `smartlocker.db` ou outros bancos locais;
- `.env` ou arquivos contendo tokens e senhas.

Mantenha `requirements.txt`, código-fonte, testes e documentação. Antes de trocar os módulos originais, confirme a compatibilidade das models e schemas com o banco migrado e com a versão do firmware.
