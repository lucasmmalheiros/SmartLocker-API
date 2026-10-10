# SmartLocker API

API REST do projeto **Smart Locker**, responsável pela autenticação do
Dashboard, gerenciamento de permissões de TAGs NFC, registro de eventos
e comunicação entre a API e os dispositivos ESP32.

> **Estado da integração:** a API possui endpoints para enfileirar e
> confirmar comandos remotos, mas o firmware ESP32 ainda precisa
> implementar a consulta, execução e confirmação desses comandos para
> que a abertura remota funcione de ponta a ponta. A estrutura real do
> banco também precisa estar alinhada às models antes da implantação.

## Tecnologias

-   Python 3.14+
-   FastAPI
-   SQLAlchemy
-   SQLite
-   Pydantic
-   Uvicorn
-   Pytest para testes

## Estrutura do projeto

``` text
SmartLocker_API/
├── app/
│   ├── __init__.py
│   ├── main.py                  # API consolidada
│   ├── database.py
│   ├── models.py
│   └── schemas.py
├── tests/
│   └── test_api_consolidada.py
├── .gitignore
├── requirements.txt
└── README.md
```

A versão consolidada da API está no arquivo **`app/main.py`**. Não é
necessário criar nem manter um arquivo chamado
`main_api_consolidada.py`. Os schemas utilizados pela API ficam em
`app/schemas.py`; os modelos e a configuração de banco continuam em
`app/models.py` e `app/database.py`.

## Instalação no Windows

Abra o terminal na pasta do projeto:

``` cmd
cd C:\SmartLocker_API
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

O `requirements.txt` deve conter as dependências necessárias à execução
da API. Para executar a suíte de testes, confirme também a instalação de
`pytest` e `httpx` no ambiente virtual.

## Configuração de credenciais do ESP32

Cada ESP32 deve possuir um token próprio. Configure a variável de
ambiente `SMARTLOCKER_ESP32_TOKENS` como um objeto JSON que associe o
MAC do dispositivo ao token correspondente.

Exemplo apenas ilustrativo no CMD do Windows:

``` cmd
set SMARTLOCKER_ESP32_TOKENS={"AA:BB:CC:DD:EE:01":"SUBSTITUA_POR_UM_TOKEN_FORTE"}
```

No PowerShell, a forma equivalente é:

``` powershell
$env:SMARTLOCKER_ESP32_TOKENS='{"AA:BB:CC:DD:EE:01":"SUBSTITUA_POR_UM_TOKEN_FORTE"}'
```

Substitua o MAC e o token pelos valores reais. Não publique tokens,
senhas, arquivos `.env` ou credenciais no GitHub. O middleware aceita o
token do dispositivo no cabeçalho `X-Device-Token` ou como
`Authorization: Bearer <token>`. Algumas rotas sem MAC no caminho também
precisam receber `X-Device-MAC`.

## Banco de dados

A conexão SQLite padrão está configurada em `app/database.py` para usar
`smartlocker.db` no diretório de execução.

**A API não cria automaticamente as tabelas ao ser importada.** O banco
deve ser preparado por meio do processo de inicialização/migração
definido pela equipe responsável. Não apague, recrie ou altere o banco
de dados existente como parte da inicialização da API.

As models atuais representam, entre outras, as seguintes tabelas:

-   `locker`: dados e estado dos armários;
-   `tags`: cadastro global das TAGs NFC;
-   `tag_locker_permissions`: autorização de TAGs por armário;
-   `access_logs`: eventos e histórico;
-   `comandos_pendentes`: fila de comandos destinados ao ESP32;
-   `leituras_temporarias`: leituras temporárias de TAG.

A compatibilidade entre essas models e o schema instalado precisa ser
confirmada antes da implantação. As migrações e alterações no banco
devem ser coordenadas com a pessoa responsável pelo banco.

## Executar a API

Com o ambiente virtual ativado e as variáveis de ambiente configuradas,
execute o módulo principal:

``` cmd
python -m uvicorn app.main:app --reload
```

A API fica normalmente disponível em `http://127.0.0.1:8000`. A
documentação interativa do FastAPI fica em `http://127.0.0.1:8000/docs`,
e o schema OpenAPI em `http://127.0.0.1:8000/openapi.json`.

**Atenção:** não inicie a API contra um banco compartilhado ou de
produção sem confirmar a compatibilidade do schema e as credenciais. A
importação da API não deve ser usada como mecanismo para criar ou migrar
as tabelas.

## Autenticação do Dashboard

O fluxo atual usa uma senha por armário, configurada inicialmente pelo
dispositivo, e um token Bearer para as chamadas seguintes do Dashboard.
Não há, nesta versão, contas individuais de usuários nem
compartilhamento de acesso entre usuários.

### 1. Configurar a senha do armário

`POST /esp32/lockers/configurar-senha`

A requisição deve ser autenticada com o token individual do ESP32. O
corpo segue o schema `ConfigurarSenhaArmario`, definido em
`app/schemas.py`. Consulte `/docs` para os campos exatos da versão
instalada. A senha não deve ser enviada por canais públicos.

### 2. Autenticar o Dashboard

`POST /dashboard/autenticar`

Envie o MAC do armário e a senha configurada. Em caso de sucesso, a API
retorna um token para autenticar as requisições seguintes. Envie-o no
cabeçalho:

``` http
Authorization: Bearer SEU_TOKEN_DO_DASHBOARD
```

### 3. Rotas do Dashboard

As rotas protegidas do Dashboard utilizam o token Bearer obtido na
autenticação. Entre as operações disponibilizadas pela versão
consolidada estão:

  Operação                           Método e endpoint
  ---------------------------------- --------------------------------
  Consultar o armário autenticado    `GET /dashboard/meu-armario`
  Listar TAGs do armário             `GET /dashboard/tags`
  Cadastrar/autorizá-la no armário   `POST /dashboard/tags`
  Remover autorização de uma TAG     `DELETE /dashboard/tags/{uid}`
  Consultar histórico                `GET /dashboard/historico`
  Solicitar abertura remota          `POST /dashboard/abrir`

Consulte `/docs` para conferir os campos exatos dos corpos de requisição
e das respostas da versão instalada. As rotas globais legadas de
gerenciamento não devem ser usadas pelo Dashboard atual.

## Comunicação com o ESP32

O ESP32 deve autenticar-se com seu token individual. Dependendo da rota,
a identificação do dispositivo é informada no caminho ou no cabeçalho
`X-Device-MAC`. O token pode ser enviado por `X-Device-Token` ou
`Authorization: Bearer <token>`.

A API disponibiliza rotas para sincronização de TAGs, registro de
eventos e tratamento de comandos pendentes. Os caminhos e os campos
exatos podem ser consultados na documentação interativa em `/docs`.

### Abertura remota: limitação atual

A API pode validar condições do armário e enfileirar um comando de
abertura, mas o firmware precisa consultar a fila, executar o comando
com segurança e confirmar o resultado. Enquanto essa lógica não estiver
implementada e testada no ESP32, a abertura remota **não está completa
de ponta a ponta**.

A indisponibilidade de rede não deve resultar em abertura automática. A
autorização física por TAG ADMIN também precisa continuar sendo validada
pelo firmware; a API não consegue comprovar uma interação física que o
dispositivo não reporte.

## Testes

Execute os testes com o ambiente virtual ativado:

``` cmd
python -m pytest tests\test_api_consolidada.py -q
```

Os testes devem usar banco SQLite em memória ou outra configuração
isolada de teste. Não execute testes contra o banco de dados real ou
compartilhado.

## GitHub e arquivos que não devem ser enviados

Não envie ao repositório:

-   `.venv/`;
-   `__pycache__/`, arquivos `.pyc` e `.pytest_cache/`;
-   o banco local `smartlocker.db`;
-   arquivos `.env` ou quaisquer tokens e senhas reais.

Confira o `.gitignore` antes de fazer o commit.

## Antes da implantação

1.  Confirmar com a pessoa responsável pelo banco que as tabelas e
    colunas instaladas são compatíveis com `app/models.py`.
2.  Manter as migrações do banco sob responsabilidade de quem as
    administra; não recriar nem alterar o banco manualmente.
3.  Confirmar os tokens individuais dos ESP32 e não armazená-los no
    GitHub.
4.  Integrar e testar no firmware a consulta, execução e confirmação de
    comandos remotos.
5.  Validar as requisições e respostas com o Dashboard usando `/docs`
    como referência da API em execução.
