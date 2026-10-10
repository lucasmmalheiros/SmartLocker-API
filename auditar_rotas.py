
import ast
from pathlib import Path

arquivo = Path("app/main_com_autenticacao.py")
codigo = arquivo.read_text(encoding="utf-8")
arvore = ast.parse(codigo)

metodos_http = {
    "get", "post", "put", "patch",
    "delete", "options", "head"
}

print("=== AUDITORIA ESTATICA DAS ROTAS ===")

for no in ast.walk(arvore):
    if not isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
        continue

    for decorador in no.decorator_list:
        if not isinstance(decorador, ast.Call):
            continue

        funcao = decorador.func
        if not isinstance(funcao, ast.Attribute):
            continue

        if not isinstance(funcao.value, ast.Name):
            continue

        if funcao.value.id != "app":
            continue

        if funcao.attr not in metodos_http:
            continue

        caminho = (
            ast.unparse(decorador.args[0])
            if decorador.args
            else "CAMINHO_NAO_IDENTIFICADO"
        )

        chamadas = set()

        for item in ast.walk(no):
            if isinstance(item, ast.Call):
                if isinstance(item.func, ast.Name):
                    chamadas.add(item.func.id)
                else:
                    chamadas.add(ast.unparse(item.func))

        palavras = (
            "token", "auth", "admin",
            "esp32", "permission", "validar"
        )

        verificacoes = sorted(
            chamada for chamada in chamadas
            if any(p in chamada.lower() for p in palavras)
        )

        print(f"\n{decorador.func.attr.upper()} {caminho}")
        print(f"  Funcao: {no.name}")
        print(
            "  Chamadas relacionadas a seguranca: "
            + (", ".join(verificacoes) if verificacoes else "nenhuma identificada")
        )

print("\n=== FIM DA AUDITORIA ===")
