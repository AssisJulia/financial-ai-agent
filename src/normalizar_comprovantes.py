"""Etapa 3.2 - normalizacao conservadora dos comprovantes.

Nao inventa dados, nao remove duplicatas e nao libera comprovantes.
Entrada: data/processed/comprovantes_consolidados_brutos.csv
Saidas: data/processed/comprovantes_normalizados.csv (PRIVADO)
        results/diagnostico_normalizacao.json (somente contagens agregadas)

Executar da pasta do projeto:
    .\\.venv\\Scripts\\python.exe src\\normalizar_comprovantes.py
"""

from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
import csv
import json
import re
import unicodedata

ROOT = Path(__file__).resolve().parent.parent
ENTRADA = ROOT / "data" / "processed" / "comprovantes_consolidados_brutos.csv"
SAIDA = ROOT / "data" / "processed" / "comprovantes_normalizados.csv"
RELATORIO = ROOT / "results" / "diagnostico_normalizacao.json"

MESES = {
    "JAN": 1, "FEB": 2, "FEV": 2, "MAR": 3, "APR": 4, "ABR": 4,
    "MAY": 5, "MAI": 5, "JUN": 6, "JUL": 7, "AUG": 8, "AGO": 8,
    "SEP": 9, "SET": 9, "OCT": 10, "OUT": 10, "NOV": 11, "DEC": 12, "DEZ": 12,
}


def tirar_acentos(texto):
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(c)
    )


def normalizar_texto(texto):
    return " ".join(tirar_acentos((texto or "").strip()).upper().split())


def normalizar_protocolo(texto):
    """Formata apenas identificadores PAG-AAAA-NNNNNN reconheciveis, sem inferencia."""
    texto = (texto or "").strip().upper().replace(" ", "")
    if not texto:
        return "", "protocolo_ausente"
    if re.fullmatch(r"PAG-\d{4}-\d{6}", texto):
        return texto, None
    match = re.fullmatch(r"PAG(\d{4})(\d{6})", texto)
    if match:
        return f"PAG-{match.group(1)}-{match.group(2)}", None
    return "", "protocolo_formato_desconhecido"


def normalizar_data(texto, origem=""):
    texto = str(texto or "").strip()
    if not texto:
        return "", "data_ausente"
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
            dt = datetime.strptime(texto, "%Y-%m-%d").date()
        elif re.fullmatch(r"\d{2}/\d{2}/\d{4}", texto):
            dt = datetime.strptime(texto, "%d/%m/%Y").date()
        elif re.fullmatch(r"\d{2}/\d{2}/\d{2}", texto):
            # No exercicio, as datas de dois digitos correspondem aos anos 20xx.
            dia, mes, ano = map(int, texto.split("/"))
            dt = datetime(2000 + ano, mes, dia).date()
        elif re.fullmatch(r"\d{8}", texto):
            dt = datetime.strptime(texto, "%Y%m%d").date()
        else:
            m = re.fullmatch(r"(\d{1,2})-([A-Za-zÀ-ÿ]{3})-(\d{4})", texto)
            if m:
                mes = MESES.get(tirar_acentos(m.group(2)).upper())
                if mes is None:
                    return "", "data_mes_desconhecido"
                dt = datetime(int(m.group(3)), mes, int(m.group(1))).date()
            elif origem == "EXCEL" and re.fullmatch(r"\d{5}(?:\.0)?", texto):
                # Considerar serial Excel apenas quando a origem realmente for Excel.
                dt = (datetime(1899, 12, 30) + timedelta(days=int(float(texto)))).date()
            else:
                return "", "data_formato_desconhecido"
        if not 2000 <= dt.year <= 2099:
            return "", "data_ano_fora_intervalo"
        return dt.isoformat(), None
    except (ValueError, OverflowError):
        return "", "data_calendario_invalida"


def normalizar_valor(texto, layout=""):
    """Valor monetario com duas casas; rejeita formatos ambiguos, sem arredondar."""
    bruto = str(texto or "").strip()
    if not bruto:
        return "", "valor_ausente"
    s = re.sub(r"\s+", "", bruto.upper().replace("R$", "").replace("BRL", ""))
    if not re.fullmatch(r"-?[\d.,]+", s):
        return "", "valor_formato_desconhecido"
    if layout == "TXT_FIXO":
        if not re.fullmatch(r"-?\d{12,13}", s):
            return "", "valor_fixo_formato_invalido"
        valor = Decimal(int(s)) / Decimal(100)
    else:
        # Uma unica pontuacao seguida de tres digitos e ambigua:
        # pode significar decimal ou separador de milhar.
        if re.fullmatch(r"-?\d{1,3}[.,]\d{3}", s):
            return "", "valor_separador_ambiguo"
        if "," in s and "." in s:
            ultimo_ponto = s.rfind(".")
            ultima_virgula = s.rfind(",")
            decimal = "." if ultimo_ponto > ultima_virgula else ","
            milhar = "," if decimal == "." else "."
            partes = s.split(decimal)
            if len(partes) != 2 or len(partes[1]) not in (1, 2):
                return "", "valor_separadores_invalidos"
            esquerda = partes[0].lstrip("-")
            if not re.fullmatch(r"\d{1,3}(?:" + re.escape(milhar) + r"\d{3})+", esquerda):
                return "", "valor_separadores_invalidos"
            s = s.replace(milhar, "").replace(decimal, ".")
        elif "," in s:
            if s.count(",") != 1 or len(s.split(",")[1]) not in (1, 2):
                return "", "valor_separador_ambiguo"
            s = s.replace(",", ".")
        elif "." in s:
            if s.count(".") != 1 or len(s.split(".")[1]) not in (1, 2):
                return "", "valor_separador_ambiguo"
        try:
            valor = Decimal(s)
        except InvalidOperation:
            return "", "valor_formato_desconhecido"
    if valor <= 0:
        return str(valor), "valor_nao_positivo"
    return f"{valor:.2f}", None


def normalizar_forma(texto):
    s = normalizar_texto(texto)
    if "PIX" in s:
        return "PIX", None
    if "TED" in s:
        return "TED", None
    if "BOL" in s:
        return "BOLETO", None
    return "", "forma_nao_reconhecida" if s else "forma_ausente"


def normalizar_registro(registro):
    avisos = []
    def tratar(valor_erro):
        valor, erro = valor_erro
        if erro:
            avisos.append(erro)
        return valor

    novo = dict(registro)  # mantem origem e valores brutos para auditoria
    novo["protocolo_norm"] = tratar(normalizar_protocolo(registro.get("protocolo")))
    novo["data_norm"] = tratar(normalizar_data(registro.get("data"), registro.get("origem", "")))
    novo["valor_norm"] = tratar(normalizar_valor(registro.get("valor"), registro.get("layout", "")))
    novo["fornecedor_norm"] = normalizar_texto(registro.get("fornecedor", ""))
    novo["centro_custo_norm"] = normalizar_texto(registro.get("centro_custo", "")).replace(" ", "")
    novo["forma_norm"] = tratar(normalizar_forma(registro.get("forma", "")))
    novo["cnpj_norm"] = re.sub(r"\D", "", registro.get("cnpj", "") or "")
    if novo["cnpj_norm"] and len(novo["cnpj_norm"]) != 14:
        avisos.append("cnpj_formato_invalido")
    via = (registro.get("via") or "").strip()
    novo["via_norm"] = via if via in ("1", "2") else ""
    if not novo["via_norm"]:
        avisos.append("via_invalida_ou_ausente")
    emitido = (registro.get("emitido_em") or "").strip()
    novo["emitido_em_norm"] = tratar(normalizar_data(emitido)) if emitido else ""
    if not novo["fornecedor_norm"]:
        avisos.append("fornecedor_ausente")
    if not novo["centro_custo_norm"]:
        avisos.append("centro_custo_pendente_cadastro")

    bloqueadores = ["protocolo_norm", "data_norm", "valor_norm", "fornecedor_norm", "via_norm"]
    bloqueado = any(not novo[c] for c in bloqueadores) or "valor_nao_positivo" in avisos
    if bloqueado:
        situacao = "REVISAR"
    elif not novo["centro_custo_norm"]:
        situacao = "PENDENTE_CADASTRO"
    else:
        situacao = "NORMALIZADO"
    novo["situacao_qualidade"] = situacao
    novo["avisos_qualidade"] = "|".join(sorted(set(avisos)))
    return novo, sorted(set(avisos))


def executar():
    if not ENTRADA.is_file():
        raise FileNotFoundError(f"Execute antes consolidar_base.py: {ENTRADA}")
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    contagem = Counter()
    motivos = Counter()
    origens = Counter()
    pares_protocolos = Counter()
    campos_novos = [
        "protocolo_norm", "data_norm", "valor_norm", "fornecedor_norm",
        "centro_custo_norm", "forma_norm", "cnpj_norm", "via_norm",
        "emitido_em_norm", "situacao_qualidade", "avisos_qualidade",
    ]
    with ENTRADA.open(encoding="utf-8-sig", newline="") as e, SAIDA.open("w", encoding="utf-8-sig", newline="") as s:
        leitor = csv.DictReader(e)
        campos = leitor.fieldnames or []
        obrigatorios = {"id_registro", "protocolo", "data", "valor", "fornecedor", "centro_custo", "layout", "origem"}
        if not obrigatorios.issubset(campos):
            raise ValueError(f"Colunas necessarias ausentes: {sorted(obrigatorios - set(campos))}")
        escritor = csv.DictWriter(s, fieldnames=campos + [c for c in campos_novos if c not in campos])
        escritor.writeheader()
        for r in leitor:
            novo, avisos = normalizar_registro(r)
            escritor.writerow(novo)
            contagem[novo["situacao_qualidade"]] += 1
            motivos.update(avisos)
            origens[r["origem"]] += 1
            if novo["protocolo_norm"]:
                pares_protocolos[novo["protocolo_norm"]] += 1

    repetidos = [n for n in pares_protocolos.values() if n > 1]
    resultado = {
        "etapa": "normalizacao_sem_deduplicar_sem_autorizacao",
        "total_registros": sum(contagem.values()),
        "situacoes": dict(contagem),
        "por_origem": dict(origens),
        "avisos_por_tipo": dict(motivos),
        "grupos_protocolo_repetido_normalizado": len(repetidos),
        "linhas_em_grupos_repetidos": sum(repetidos),
        "notas": [
            "NORMALIZADO NAO significa autorizado a enviar.",
            "PENDENTE_CADASTRO requer avaliar fornecedor, centro de custo e area dona.",
            "REVISAR nao deve gerar envio automatico.",
            "Protocolos repetidos nao sao deduplicados nesta etapa.",
            "Os dados individuais permanecem apenas em data/processed/.",
        ],
    }
    RELATORIO.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=" * 55)
    print("NORMALIZACAO CONSERVADORA")
    print("=" * 55)
    print("Total de registros:", resultado["total_registros"])
    print("Status:", resultado["situacoes"])
    print("Avisos por tipo:", resultado["avisos_por_tipo"])
    print("Protocolos repetidos (grupos):", resultado["grupos_protocolo_repetido_normalizado"])
    print("Arquivo privado:", SAIDA)
    print("Relatorio agregado:", RELATORIO)
    print("ATENCAO: Nenhum pagamento foi aprovado ou liberado para envio.")


if __name__ == "__main__":
    executar()
