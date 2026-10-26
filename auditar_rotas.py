# auditar_rotas.py
"""
Script de Auditoria Estática de Rotas e Segurança.
Utiliza a biblioteca nativa 'ast' (Abstract Syntax Tree) do Python para analisar
o código-fonte da API sem executá-lo, identificando todas as rotas declaradas no FastAPI
e mapeando chamadas relacionadas à segurança, autenticação e escopo por armário.
"""

import ast
from pathlib import Path


def auditar_arquivo_api(caminho_arquivo: str = "app/main.py") -> None:
    """
    Lê o arquivo da API, constrói a árvore sintática abstrata (AST)
    e exibe um relatório estruturado com as rotas HTTP e mecanismos de segurança encontrados.
    """
    arquivo = Path(caminho_arquivo)
    
    if not arquivo.exists():
        print(f"[ERRO] Arquivo não encontrado: {caminho_arquivo}")
        return

    codigo = arquivo.read_text(encoding="utf-8")
    arvore = ast.parse(codigo)

    metodos_http = {"get", "post", "put", "patch", "delete", "options", "head"}

    print("=== AUDITORIA ESTÁTICA DAS ROTAS E SEGURANÇA ===")

    for no in ast.walk(arvore):
        # Filtra apenas definições de funções (síncronas ou assíncronas)
        if not isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue

        for decorador in no.decorator_list:
            # Verifica se o decorador é uma chamada de função (ex: @app.get(...) ou @router.post(...))
            if not isinstance(decorador, ast.Call):
                continue

            funcao = decorador.func
            if not isinstance(funcao, ast.Attribute):
                continue

            # Garante que o decorador pertença à instância 'app' ou a um 'router'
            if not isinstance(funcao.value, ast.Name):
                continue

            if funcao.value.id not in {"app", "router"}:
                continue

            if funcao.attr not in metodos_http:
                continue

            # Extrai o caminho relativo da rota (ex: "/dashboard/tags")
            caminho = (
                ast.unparse(decorador.args[0])
                if decorador.args
                else "CAMINHO_NÃO_IDENTIFICADO"
            )

            # Mapeia todas as chamadas de funções/métodos dentro do corpo do endpoint
            chamadas = set()
            for item in ast.walk(no):
                if isinstance(item, ast.Call):
                    if isinstance(item.func, ast.Name):
                        chamadas.add(item.func.id)
                    else:
                        chamadas.add(ast.unparse(item.func))

            # Palavras-chave relevantes para auditoria de segurança e controle de acesso
            palavras_chave_seguranca = (
                "token", "auth", "admin", "esp32", "permission",
                "validar", "verificar", "obter", "proteger"
            )

            verificacoes = sorted(
                chamada for chamada in chamadas
                if any(p in chamada.lower() for p in palavras_chave_seguranca)
            )

            # CORREÇÃO PYLANCE: Usa 'funcao.attr' (já validado como ast.Attribute)
            # em vez de 'decorador.func.attr' que é interpretado como ast.expr genérico.
            print(f"\n[{funcao.attr.upper()}] {caminho}")
            print(f"  └─ Função Handler: {no.name}")
            print(
                "  └─ Mecanismos de Segurança Detectados: "
                + (", ".join(verificacoes) if verificacoes else "Nenhum identificado")
            )

    print("\n=== AUDITORIA CONCLUÍDA COM SUCESSO ===")


if __name__ == "__main__":
    auditar_arquivo_api()