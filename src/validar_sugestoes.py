r"""Etapa 4.5B: conferir sugestoes contra comprovantes.

Execucao na raiz do projeto Windows:
    .\.venv\Scripts\python.exe src\validar_sugestoes.py

Nao altera pedidos, decisoes, regras de acesso nem envia comprovantes.
As correspondencias por similaridade permanecem PROPOSTAS, jamais autorizacoes.
"""

from collections import Counter
from pathlib import Path
import csv
import json

from motor_busca import consolidar_pagamentos, construir_indice, buscar_pedido

ROOT = Path(__file__).resolve().parent.parent
DIR_DADOS = ROOT / "data" / "processed"
PEDIDOS = DIR_DADOS / "pedidos_interpretados.csv"
SUGESTOES = DIR_DADOS / "sugestoes_fornecedores.csv"
PAGAMENTOS = DIR_DADOS / "comprovantes_com_cadastro.csv"
DIVERGENCIAS = DIR_DADOS / "divergencias_treino_privado.csv"
SAIDA_PRIVADA = DIR_DADOS / "validacao_sugestoes_privada.csv"
RELATORIO = ROOT / "results" / "diagnostico_validacao_sugestoes.json"

STATUS_FORTE = "SUGESTAO_FORTE_PARA_CONFERIR"
CAMPOS_SAIDA = [
    "id_pedido", "status_sugestao", "status_validacao", "mencao_fornecedor",
    "sugestao_1", "score_1", "quantidade_candidatos", "status_busca",
    "protocolo_candidato", "evidencias_exatas", "outro_fornecedor_com_candidato",
]


def ler_csv(caminho):
    with caminho.open("r", encoding="utf-8-sig", newline="") as arquivo:
        yield from csv.DictReader(arquivo)


def validar_uma(pedido, sugestao, pagamentos, indice):
    """Valida pistas de localizacao, nunca autorizacao.

    Retorno sem divulgacao de dado sensivel. Nao transforma nomes aproximados
    em fornecedores confirmados. Nao usa valor aproximado como filtro exato.
    """
    resultado = {
        "status_validacao": "", "quantidade_candidatos": 0,
        "status_busca": "", "protocolo_candidato": "",
        "evidencias_exatas": "", "outro_fornecedor_com_candidato": "NAO",
    }
    if pedido.get("tipo_solicitacao") == "FOLHA":
        resultado["status_validacao"] = "NAO_APLICAVEL_FOLHA"
        return resultado
    if pedido.get("fornecedor_candidato"):
        resultado["status_validacao"] = "JA_TEM_FORNECEDOR_EXATO"
        return resultado
    if sugestao.get("status_sugestao") != STATUS_FORTE:
        resultado["status_validacao"] = "SUGESTAO_NAO_FORTE"
        return resultado

    nome = (sugestao.get("sugestao_1") or "").strip()
    if not nome:
        resultado["status_validacao"] = "SUGESTAO_VAZIA"
        return resultado

    pedido_proposto = dict(pedido, fornecedor_candidato=nome)
    busca = buscar_pedido(pedido_proposto, pagamentos, indice)
    candidatos = busca["pagamentos"]
    resultado["quantidade_candidatos"] = len(candidatos)
    resultado["status_busca"] = busca["status_busca"]

    # Uma sugestao forte pode ser enganosa: conferimos se a segunda opcao
    # (com score ainda relevante) tambem aponta para comprovantes elegiveis.
    segundo_nome = (sugestao.get("sugestao_2") or "").strip()
    try:
        segundo_score = float(sugestao.get("score_2") or 0)
    except ValueError:
        segundo_score = 0
    if segundo_nome and segundo_nome != nome and segundo_score >= 0.68:
        alternativo = buscar_pedido(
            dict(pedido, fornecedor_candidato=segundo_nome), pagamentos, indice
        )
        if alternativo["pagamentos"]:
            resultado["outro_fornecedor_com_candidato"] = "SIM"

    if not candidatos:
        resultado["status_validacao"] = "SEM_PAGAMENTO_COMPATIVEL"
        return resultado
    if resultado["outro_fornecedor_com_candidato"] == "SIM":
        resultado["status_validacao"] = "AMBIGUIDADE_ENTRE_FORNECEDORES"
        return resultado
    if len(candidatos) > 1:
        resultado["status_validacao"] = "MULTIPLOS_PAGAMENTOS"
        return resultado

    candidato = candidatos[0]
    if candidato.inconsistente or candidato.bloqueado:
        resultado["status_validacao"] = "PAGAMENTO_RESTRITO_OU_CONFLITANTE"
        return resultado

    exatas = []
    if pedido.get("protocolo_pedido"):
        exatas.append("protocolo")
    if pedido.get("data_pagamento_pedida") and pedido.get("status_data") in {"EXATA", "RELATIVA_ONTEM"}:
        exatas.append("data")
    if pedido.get("valor_pedido") and pedido.get("status_valor") == "EXATO":
        exatas.append("valor")
    resultado["evidencias_exatas"] = "|".join(exatas)
    resultado["protocolo_candidato"] = candidato.valores.get("protocolo_norm", "")

    # Mesmo uma combinacao forte de pistas NAO confirma nome por fuzzy matching;
    # a decisao so pode mudar apos validacao independente e regra de acesso.
    if "protocolo" in exatas or {"data", "valor"}.issubset(exatas):
        resultado["status_validacao"] = "CANDIDATO_COM_EVIDENCIAS_EXATAS_PARA_REVISAO"
    else:
        resultado["status_validacao"] = "CANDIDATO_COM_EVIDENCIA_INSUFICIENTE"
    return resultado


def executar():
    for p in [PEDIDOS, SUGESTOES, PAGAMENTOS]:
        if not p.is_file():
            raise FileNotFoundError(f"Falta o arquivo de uma etapa anterior: {p}")

    pedidos = {r["id_pedido"]: r for r in ler_csv(PEDIDOS)}
    with PAGAMENTOS.open("r", encoding="utf-8-sig", newline="") as fp:
        pagamentos = consolidar_pagamentos(csv.DictReader(fp))
    indice = construir_indice(pagamentos)

    contagens = Counter()
    resultado_por_id = {}
    SAIDA_PRIVADA.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    with SAIDA_PRIVADA.open("w", encoding="utf-8-sig", newline="") as fs:
        writer = csv.DictWriter(fs, fieldnames=CAMPOS_SAIDA)
        writer.writeheader()
        vistos = set()
        for sugestao in ler_csv(SUGESTOES):
            id_pedido = sugestao["id_pedido"]
            if id_pedido in vistos:
                raise ValueError("ID duplicado em sugestoes_fornecedores.csv")
            vistos.add(id_pedido)
            pedido = pedidos.get(id_pedido)
            if pedido is None:
                raise ValueError("ID de sugestao nao encontrado na base de pedidos")
            validacao = validar_uma(pedido, sugestao, pagamentos, indice)
            linha = {**{c: sugestao.get(c, "") for c in CAMPOS_SAIDA}, **validacao}
            writer.writerow(linha)
            status = validacao["status_validacao"]
            contagens[status] += 1
            resultado_por_id[id_pedido] = status

    amostra_treino = Counter()
    if DIVERGENCIAS.is_file():
        for r in ler_csv(DIVERGENCIAS):
            status = resultado_por_id.get(r["id_pedido"])
            if status:
                amostra_treino[f'{r["hipotese_causa"]}|{status}'] += 1

    resumo = {
        "etapa": "validacao_exploratoria_de_sugestoes_sem_autorizacao",
        "pedidos_analisados": sum(contagens.values()),
        "situacoes": dict(sorted(contagens.items())),
        "divergencias_de_treino_agregadas": dict(sorted(amostra_treino.items())),
        "alertas": [
            "NENHUMA acao foi modificada; nenhum arquivo foi enviado.",
            "Candidato unico por similaridade nao confirma fornecedor nem permissao.",
            "Valor aproximado nao pode ser usado como valor exato; exige esclarecimento ou outra evidencia.",
            "Amostra de treinamento nao estima o desempenho nos 7800 pedidos sem rotulo.",
            "Detalhes por pedido permanecem somente em data/processed/.",
        ],
    }
    RELATORIO.write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")
    print("CONFERENCIA DE SUGESTOES VS COMPROVANTES")
    print("Pedidos analisados:", resumo["pedidos_analisados"])
    print("Resultados:", resumo["situacoes"])
    if amostra_treino:
        print("Divergencias de treino (agregadas):", resumo["divergencias_de_treino_agregadas"])
    print("Relatorio:", RELATORIO)
    print("Detalhes privados:", SAIDA_PRIVADA)
    print("ATENCAO: nenhuma decisao foi alterada e nenhum arquivo foi enviado.")
    return resumo


if __name__ == "__main__":
    executar()
