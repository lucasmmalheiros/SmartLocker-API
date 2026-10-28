# app/security.py

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# -----------------------------------------------------------------------------
# GERENCIAMENTO TEMPORAL E CONVERSÃO DE FUSO HORÁRIO (MULTIPLATAFORMA)
# -----------------------------------------------------------------------------
# Tenta carregar a base temporal IANA oficial ("America/Sao_Paulo").
# Caso o ambiente Linux/Termux não possua a base de dados temporal do SO instalada,
# executa o fallback transparente para o fuso fixo UTC-3 (Horário Oficial de Brasília).
try:
    FUSO_HORARIO_BRASILIA = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    FUSO_HORARIO_BRASILIA = timezone(timedelta(hours=-3))


def agora_brasilia() -> datetime:
    """
    Retorna o objeto 'datetime' atual explicitamente localizado no fuso horário de Brasília (UTC-3).
    Garante que horários de logs e heartbeats não sofram desvios por fuso do servidor onde a API for hospedada.
    """
    return datetime.now(FUSO_HORARIO_BRASILIA)


def normalizar_data(data: datetime) -> datetime:
    """
    Recebe um objeto 'datetime' e assegura o alinhamento com o fuso horário de Brasília.
    
    Se o parâmetro recebido for uma data ingênua (sem tzinfo/fuso explícito), associa
    diretamente a zona de Brasília. Se já possuir outro fuso, realiza a conversão correspondente.
    """
    if data.tzinfo is None:
        return data.replace(tzinfo=FUSO_HORARIO_BRASILIA)
    return data.astimezone(FUSO_HORARIO_BRASILIA)


def data_para_banco(data: datetime) -> datetime:
    """
    Prepara um objeto 'datetime' para persistência no banco SQLite.
    
    Como o SQLite armazena datas de forma simplificada sem metadados de fuso horário,
    esta função converte a data para o horário local de Brasília e remove a propriedade 'tzinfo',
    evitando divergências de fuso durante consultas brutas na base de dados.
    """
    return normalizar_data(data).replace(tzinfo=None)


def formatar_data_br(data: datetime | None) -> str | None:
    """
    Converte um objeto 'datetime' de banco em uma string formatada no padrão brasileiro:
    'DD/MM/AAAA HH:MM:SS' para consumo na interface da Dashboard.
    """
    if data is None:
        return None
    return normalizar_data(data).strftime("%d/%m/%Y %H:%M:%S")


# -----------------------------------------------------------------------------
# CRIPTOGRAFIA, HASHING E AUTENTICAÇÃO DE TOKENS
# -----------------------------------------------------------------------------
def gerar_hash_sha256(valor: str) -> str:
    """
    Aplica o algoritmo SHA-256 sobre a string informada e retorna o hash em formato hexadecimal.
    
    Utilizado para proteger as senhas dos armários e os tokens de sessão armazenados
    na coluna 'configuracoes' do banco de dados, impedindo o vazamento de credenciais em texto plano.
    """
    return hashlib.sha256(valor.strip().encode("utf-8")).hexdigest()


def gerar_token_bearer() -> str:
    """
    Gera uma string alfanumérica de 32 bytes de entropia com alta segurança criptográfica.
    
    Utilizado para a criação dos tokens de sessão 'Bearer' fornecidos à Dashboard
    após a autenticação bem-sucedida no armário.
    """
    return secrets.token_urlsafe(32)


def comparar_tokens(token_a: str, token_b: str) -> bool:
    """
    Realiza a comparação lógica entre dois hashes de autenticação em tempo constante.
    
    O uso da função 'secrets.compare_digest' previne ataques de análise de tempo (Timing Attacks),
    onde um atacante tenta adivinhar o token medindo o tempo de resposta da CPU na comparação.
    """
    return secrets.compare_digest(token_a, token_b)