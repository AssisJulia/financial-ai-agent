"""Etapa 4.2: extrair pistas dos pedidos (SEM matching/autorizacao).

Execucao na raiz do projeto:
    .\\.venv\\Scripts\\python.exe src\\interpretar_pedidos.py

Entradas privadas:
    data/processed/pedidos_unificados.csv
    data/input/base_candidato/centros_de_custo.xlsx

Saida privada: data/processed/pedidos_interpretados.csv
Relatorio publico (agregado): results/diagnostico_interpretacao.json

Este extrator e um baseline deterministico, nao e um LLM. Pistas ambiguas ou
nao reconhecidas permanecem vazias para uma etapa futura de busca/IA com revisao.
Nenhum pagamento e identificado ou liberado nesta etapa.
"""

from collections import Counter
from datetime import datetime, timedelta, date
from decimal import Decimal, InvalidOperation
from pathlib import Path
import csv
import json
import re
import unicodedata

from cadastros_permissoes import carregar_cadastros

ROOT = Path(__file__).resolve().parent.parent
ENTRADA = ROOT / "data" / "processed" / "pedidos_unificados.csv"
SAIDA = ROOT / "data" / "processed" / "pedidos_interpretados.csv"
RELATORIO = ROOT / "results" / "diagnostico_interpretacao.json"

MESES = {
    "JANEIRO": 1, "FEVEREIRO": 2, "MARCO": 3, "ABRIL": 4,
    "MAIO": 5, "JUNHO": 6, "JULHO": 7, "AGOSTO": 8,
    "SETEMBRO": 9, "OUTUBRO": 10, "NOVEMBRO": 11, "DEZEMBRO": 12,
}
MES_RE = "|".join(MESES.keys())
ISO = re.compile(r"(?<!\d)(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)")
BR = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?(?!\d)")
EXTENSO = re.compile(rf"(?<!\d)(\d{{1,2}})\s+DE\s+({MES_RE})(?:\s+DE\s+(20\d{{2}}))?\b")
MES = re.compile(rf"\b({MES_RE})\b")
MES_ANO = re.compile(r"(?<!\d)(0?[1-9]|1[0-2])/(20\d{2})(?!\d)")
# Extrair "15,4 mil" antes de extrair valores com centavos.
VALOR_MIL = re.compile(r"(?<![\w/])(?:R\$\s*)?(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d{1,6}(?:,\d{1,2})?)\s+MIL\b")
VALOR_EXATO = re.compile(r"(?<![\w/])(?:R\$\s*)?(\d{1,3}(?:\.\d{3})*,\d{2}|\d{4,},\d{2})(?!\d)")
PROTOCOLO = re.compile(r"(?<!\w)PAG[\s\-]*2026[\s\-]*(\d{1,6})(?!\d)")


def normalizar_texto(valor):
    txt = unicodedata.normalize("NFKD", str(valor or "").upper())
    return "".join(c for c in txt if not unicodedata.combining(c))


def so_tokens(valor):
    # Remove pontuacao sem juntar palavras, preservando '&' em nomes empresariais.
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9&]+", " ", normalizar_texto(valor))).strip()


def catalogo_fornecedores(nomes):
    """Pares (nome oficial normalizado, forma comparavel), maior nome primeiro."""
    pares = [(nome, so_tokens(nome)) for nome in nomes if so_tokens(nome)]
    return sorted(pares, key=lambda t: len(t[1]), reverse=True)


def extrair_fornecedor(texto, catalogo):
    t = f" {so_tokens(texto)} "
    encontrados = [nome for nome, tokens in catalogo if f" {tokens} " in t]
    # Alguns nomes do cadastro podem estar contidos integralmente em outro.
    if encontrados:
        maior = encontrados[0]
        encontrados = [n for n in encontrados if not (n != maior and so_tokens(n) in so_tokens(maior))]
    if len(encontrados) == 1:
        return encontrados[0], "EXATO_CADASTRO"
    if encontrados:
        return "", "MULTIPLOS_FORNECEDORES"
    return "", "NAO_RECONHECIDO"


def data_do_pedido(valor):
    # O CSV tem 'YYYY-MM-DD HH:MM'; Slack/EML podem usar ISO com fuso.
    try:
        return datetime.fromisoformat(str(valor).strip()).date()
    except (ValueError, TypeError):
        return None


def data_valida(ano, mes, dia):
    try:
        return date(int(ano), int(mes), int(dia)).isoformat()
    except (ValueError, TypeError, OverflowError):
        return ""


def extrair_data(texto, data_hora):
    """Retorna (data exata, mes de referencia, status); nunca inventa um dia."""
    t = normalizar_texto(texto)
    base = data_do_pedido(data_hora)
    ano_default = base.year if base else None

    m = ISO.search(t)
    if m:
        dt = data_valida(*m.groups())
        return dt, dt[5:7] if dt else "", "EXATA" if dt else "INVALIDA"

    m = BR.search(t)
    if m:
        dia, mes, ano = m.groups()
        ano = ano or ano_default
        if ano is None:
            return "", str(int(mes)).zfill(2), "ANO_NAO_IDENTIFICADO"
        dt = data_valida(ano, mes, dia)
        return dt, dt[5:7] if dt else "", "EXATA" if dt else "INVALIDA"

    m = EXTENSO.search(t)
    if m:
        dia, nome_mes, ano = m.groups()
        ano = ano or ano_default
        mes = MESES[nome_mes]
        if ano is None:
            return "", f"{mes:02d}", "ANO_NAO_IDENTIFICADO"
        dt = data_valida(ano, mes, dia)
        return dt, dt[5:7] if dt else "", "EXATA" if dt else "INVALIDA"

    if re.search(r"\bONTEM\b", t):
        if base:
            dt = (base - timedelta(days=1)).isoformat()
            return dt, dt[5:7], "RELATIVA_ONTEM"
        return "", "", "RELATIVA_SEM_DATA_PEDIDO"

    m = MES_ANO.search(t)
    if m:
        return "", f"{int(m.group(1)):02d}", "MES_ANO_APENAS"

    m = MES.search(t)
    if m:
        return "", f"{MESES[m.group(1)]:02d}", "MES_APENAS"
    return "", "", "AUSENTE"


def converter_numero_br(valor):
    try:
        return Decimal(valor.replace(".", "").replace(",", "."))
    except (InvalidOperation, AttributeError):
        return None


def extrair_valor(texto):
    """Retorna (valor em reais normalizado, tipo); aproximacoes NAO sao exatas."""
    t = normalizar_texto(texto)
    m = VALOR_MIL.search(t)
    if m:
        x = converter_numero_br(m.group(1))
        if x is not None:
            return f"{(x * 1000):.2f}", "APROXIMADO_MIL"

    m = VALOR_EXATO.search(t)
    if m:
        x = converter_numero_br(m.group(1))
        if x is not None:
            antes = t[max(0, m.start() - 25):m.start()]
            aprox = bool(re.search(r"(?:CERCA\s+DE|UNS?|APROX\.?|POR\s+VOLTA\s+DE)\s*(?:R\$\s*)?$", antes))
            return f"{x:.2f}", "APROXIMADO" if aprox else "EXATO"
    return "", "AUSENTE"


def extrair_protocolo(texto):
    m = PROTOCOLO.search(normalizar_texto(texto))
    return f"PAG-2026-{int(m.group(1)):06d}" if m else ""


def interpretar_texto(texto, data_hora, catalogo):
    data, mes, status_data = extrair_data(texto, data_hora)
    valor, status_valor = extrair_valor(texto)
    nome, status_nome = extrair_fornecedor(texto, catalogo)
    protocolo = extrair_protocolo(texto)
    return {
        "protocolo_pedido": protocolo,
        "tipo_solicitacao": "FOLHA" if re.search(r"\bFOLHA\b", normalizar_texto(texto)) else "COMPROVANTE",
        "fornecedor_candidato": nome,
        "status_fornecedor": status_nome,
        "data_pagamento_pedida": data,
        "mes_referencia": mes,
        "status_data": status_data,
        "valor_pedido": valor,
        "status_valor": status_valor,
        "extracao_estado": "COM_PISTAS" if any([protocolo, nome, data, mes, valor]) else "SEM_PISTAS",
    }


def executar():
    if not ENTRADA.is_file():
        raise FileNotFoundError(f"Execute primeiro src/ler_pedidos.py: {ENTRADA}")
    cadastros = carregar_cadastros()
    catalogo = catalogo_fornecedores(cadastros["fornecedor_nome"].keys())
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.parent.mkdir(parents=True, exist_ok=True)

    contadores = {chave: Counter() for chave in ["status_fornecedor", "status_data", "status_valor", "extracao_estado"]}
    pistas = Counter()
    tipos_pedido = Counter()
    with ENTRADA.open(encoding="utf-8-sig", newline="") as entrada, SAIDA.open("w", encoding="utf-8-sig", newline="") as saida:
        leitor = csv.DictReader(entrada)
        originais = list(leitor.fieldnames or [])
        extras = [
            "protocolo_pedido", "tipo_solicitacao", "fornecedor_candidato", "status_fornecedor", "data_pagamento_pedida", "mes_referencia", "status_data", "valor_pedido", "status_valor", "extracao_estado"
        ]
        escritor = csv.DictWriter(saida, fieldnames=originais + extras)
        escritor.writeheader()
        for linha in leitor:
            # Assunto + texto sao dados nao confiaveis: aqui servem apenas para extrair pistas.
            texto = " ".join(part for part in (linha.get("assunto", ""), linha.get("texto", "")) if part)
            pistas_linha = interpretar_texto(texto, linha.get("data_hora", ""), catalogo)
            linha.update(pistas_linha)
            tipos_pedido[pistas_linha["tipo_solicitacao"]] += 1
            escritor.writerow(linha)
            for chave, contador in contadores.items():
                contador[pistas_linha[chave]] += 1
            for coluna in ("fornecedor_candidato", "data_pagamento_pedida", "mes_referencia", "valor_pedido", "protocolo_pedido"):
                if pistas_linha[coluna]:
                    pistas[coluna] += 1

    relatorio = {
        "etapa": "extracao_de_pistas_sem_matching_sem_autorizacao",
        "total_pedidos": sum(contadores["extracao_estado"].values()),
        "pistas_detectadas": dict(pistas),
        "tipos_pedido": dict(tipos_pedido),
        **{chave: dict(valor) for chave, valor in contadores.items()},
        "observacoes": [
            "Extracao deterministica; nao usa modelo de IA nesta etapa.",
            "Nomes de fornecedores sao correspondencias exatas de cadastro; erros de digitacao ainda nao sao resolvidos.",
            "Valores com 'mil' ou indicacao de aproximacao sao apenas referencias, nao valores exatos.",
            "Mes isolado ou MM/AAAA nao foi convertido arbitrariamente em dia; 'ontem' usa a data do pedido.",
            "Nenhum dado extraido do texto autoriza acesso ou identifica um pagamento definitivo.",
        ],
    }
    RELATORIO.write_text(json.dumps(relatorio, indent=2, ensure_ascii=False), encoding="utf-8")
    print("EXTRACAO DE PISTAS")
    print("Pedidos:", relatorio["total_pedidos"])
    print("Pistas detectadas:", relatorio["pistas_detectadas"])
    print("Tipos de pedido:", relatorio["tipos_pedido"])
    print("Fornecedor:", relatorio["status_fornecedor"])
    print("Data:", relatorio["status_data"])
    print("Valor:", relatorio["status_valor"])
    print("Arquivo privado:", SAIDA)
    print("Relatorio agregado:", RELATORIO)
    print("ATENCAO: Nenhum pagamento foi identificado, autorizado ou enviado.")
    return relatorio


if __name__ == "__main__":
    executar()
