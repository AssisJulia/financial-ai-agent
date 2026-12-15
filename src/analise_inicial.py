from pathlib import Path
import csv
import json

# Localização do projeto
ROOT = Path(__file__).resolve().parent.parent

# Localização da base
BASE = ROOT / "data" / "input" / "base_candidato"


def contar_csv(caminho):
    """Conta os registros de um arquivo CSV."""

    with open(caminho, encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.DictReader(arquivo)
        return sum(1 for _ in leitor)


def diagnosticar_base():

    print("=" * 55)
    print("DIAGNÓSTICO INICIAL")
    print("=" * 55)

    if not BASE.exists():
        print("ERRO: Pasta da base não encontrada!")
        print(f"Caminho esperado: {BASE}")
        return

    # 1. Comprovantes
    print("\n[1] COMPROVANTES DE PAGAMENTO")

    comprovantes = BASE / "comprovantes"

    quantidades = {}

    for formato in ["xml", "txt", "excel"]:

        pasta = comprovantes / formato

        arquivos = [
            arquivo
            for arquivo in pasta.iterdir()
            if arquivo.is_file()
        ]

        quantidades[formato] = len(arquivos)

        print(f"{formato.upper()}: {len(arquivos)} arquivos")

    total_arquivos = sum(quantidades.values())

    print(f"Total: {total_arquivos} arquivos")


    # 2. Pedidos CSV
    print("\n[2] PEDIDOS VIA CSV")

    pedidos_csv = BASE / "pedidos" / "pedidos.csv"

    qtd_csv = contar_csv(pedidos_csv)

    print(f"Pedidos CSV: {qtd_csv}")


    # 3. Pedidos Slack
    print("\n[3] PEDIDOS VIA SLACK")

    slack_path = BASE / "pedidos" / "slack_export.json"

    with open(slack_path, encoding="utf-8-sig") as arquivo:
        slack = json.load(arquivo)

    qtd_slack = len(slack["messages"])

    print(f"Pedidos Slack: {qtd_slack}")


    # 4. Pedidos por e-mail
    print("\n[4] PEDIDOS VIA E-MAIL")

    pasta_emails = BASE / "pedidos" / "emails"

    qtd_emails = len(list(pasta_emails.glob("*.eml")))

    print(f"Pedidos e-mail: {qtd_emails}")


    # 5. Total de solicitações
    print("\n[5] TOTAL DE SOLICITAÇÕES")

    total_pedidos = qtd_csv + qtd_slack + qtd_emails

    print(f"Total: {total_pedidos}")


    # 6. Base de treinamento
    print("\n[6] BASE DE TREINAMENTO")

    treino_path = BASE / "treino" / "respostas_treino.csv"

    qtd_treino = contar_csv(treino_path)

    print(f"Pedidos com gabarito: {qtd_treino}")
    print(f"Pedidos sem gabarito: {total_pedidos - qtd_treino}")


    # 7. Verificação
    print("\n[7] VERIFICAÇÃO DA ESTRUTURA")

    esperado = {
        "xml": 100,
        "txt": 50,
        "excel": 25,
    }

    estrutura_ok = all(
        quantidades[formato] == quantidade
        for formato, quantidade in esperado.items()
    )

    estrutura_ok = (
        estrutura_ok
        and total_pedidos == 8000
        and qtd_treino == 200
    )

    if estrutura_ok:
        print("OK: Quantidades de arquivos e pedidos conferem.")
    else:
        print("ATENÇÃO: Existem divergências nas quantidades.")

    print("\nDiagnóstico inicial finalizado!")


if __name__ == "__main__":
    diagnosticar_base()