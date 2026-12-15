"""Ingestão auditável de comprovantes TXT.

Layouts previstos no dicionario_layouts.md:
- CSV com ';' e cabeçalho;
- delimitado por '|' e sem cabeçalho;
- largura fixa de 103 caracteres.

Não publica/retém conta bancária completa ou código de barras na saída.
Registros estruturalmente ambíguos são registrados como rejeitados; não inventamos dados.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "data" / "input" / "base_candidato"
PASTA_TXT = BASE / "comprovantes" / "txt"
PASTA_PROCESSADA = ROOT / "data" / "processed"
PASTA_RESULTADOS = ROOT / "results"

CAMPOS = [
    "protocolo", "data", "valor", "fornecedor", "cnpj", "centro_custo",
    "forma", "via", "conta_final4", "layout", "arquivo_origem", "linha_origem",
]
CAMPOS_OBRIGATORIOS = ("protocolo", "data", "valor", "fornecedor", "centro_custo")


def identificar_codificacao(conteudo: bytes) -> tuple[str, str]:
    """Decodifica sem substituição silenciosa de bytes."""
    try:
        return conteudo.decode("utf-8-sig"), "UTF-8"
    except UnicodeDecodeError:
        return conteudo.decode("cp1252"), "Windows-1252"


def identificar_layout(primeira_linha: str) -> str:
    if primeira_linha.lower().lstrip("\ufeff ").startswith("protocolo;"):
        return "TXT_PONTO_VIRGULA"
    if "|" in primeira_linha:
        return "TXT_BARRA"
    if len(primeira_linha) == 103 or primeira_linha[:8].isdigit():
        return "TXT_FIXO"
    return "DESCONHECIDO"


def conta_final4(conta: str, forma: str) -> str:
    """Guarda somente 4 dígitos da conta; código de barras é sempre omitido."""
    if (
        not conta
        or conta.strip().upper().startswith("BOL:")
        or forma.strip().upper().startswith("BOL")
    ):
        return ""
    apenas_digitos = re.sub(r"\D", "", conta)
    return apenas_digitos[-4:] if len(apenas_digitos) >= 4 else ""


def ler_campos(linha: str, layout: str) -> tuple[dict[str, str] | None, str | None]:
    if layout == "TXT_PONTO_VIRGULA":
        campos = next(csv.reader([linha], delimiter=";", quotechar='"'))
        if len(campos) != 9:
            return None, f"quantidade_colunas_{len(campos)}_esperado_9"
        protocolo, data, valor, fornecedor, cnpj, cc, forma, conta, via = campos

    elif layout == "TXT_BARRA":
        campos = next(csv.reader([linha], delimiter="|", quotechar='"'))
        # Algumas linhas vêm com separador extra vazio logo após a data.
        # Essa correção é inequívoca e não altera o valor de qualquer campo.
        if len(campos) == 10 and campos[1] == "":
            del campos[1]
        if len(campos) != 9:
            return None, f"quantidade_colunas_{len(campos)}_esperado_9"
        data, fornecedor, cnpj, valor, forma, cc, protocolo, via, conta = campos

    elif layout == "TXT_FIXO":
        if len(linha) != 103:
            return None, f"largura_{len(linha)}_esperada_103"
        data = linha[0:8]
        valor = linha[8:21]  # centavos; conversão fica para normalização posterior
        cnpj = linha[21:35]
        fornecedor = linha[35:75]
        cc = linha[75:85]
        protocolo = linha[85:99]  # sem hífens; padronização posterior
        forma = linha[99:102]
        via = linha[102:103]
        conta = ""  # layout fixo não possui conta de destino

    else:
        return None, "layout_desconhecido"

    registro = {
        "protocolo": protocolo.strip(),
        "data": data.strip(),
        "valor": valor.strip(),
        "fornecedor": fornecedor.strip(),
        "cnpj": cnpj.strip(),
        "centro_custo": cc.strip(),
        "forma": forma.strip(),
        "via": via.strip(),
        "conta_final4": conta_final4(conta, forma),
    }
    return registro, None


def eh_cabecalho_ou_rodape(linha: str) -> bool:
    texto = linha.strip().upper()
    return (
        texto.startswith("PROTOCOLO;")
        or texto.startswith("TOTAL;")
        or texto.startswith("TOTAL|")
        or texto.startswith("99999999TOTAL")
    )


def processar_txt() -> None:
    if not PASTA_TXT.is_dir():
        raise FileNotFoundError(f"Pasta TXT não encontrada: {PASTA_TXT}")

    arquivos = sorted(PASTA_TXT.glob("*.txt"))
    if not arquivos:
        raise ValueError(f"Nenhum arquivo TXT encontrado em: {PASTA_TXT}")

    PASTA_PROCESSADA.mkdir(parents=True, exist_ok=True)
    PASTA_RESULTADOS.mkdir(parents=True, exist_ok=True)
    destino = PASTA_PROCESSADA / "comprovantes_txt.csv"

    layouts = Counter()
    codificacoes = Counter()
    faltantes = Counter()
    causas_rejeicao = Counter()
    erros = []
    recuperados = 0
    ignorados_controle = 0
    separadores_extras_corrigidos = 0

    with destino.open("w", encoding="utf-8-sig", newline="") as saida:
        escritor = csv.DictWriter(saida, fieldnames=CAMPOS)
        escritor.writeheader()

        for arquivo in arquivos:
            try:
                texto, codificacao = identificar_codificacao(arquivo.read_bytes())
            except UnicodeError as exc:
                erros.append({"arquivo": arquivo.name, "linha": None, "motivo": "falha_decodificacao"})
                causas_rejeicao["falha_decodificacao"] += 1
                print(f"{arquivo.name}: erro de decodificação ({type(exc).__name__})")
                continue

            codificacoes[codificacao] += 1
            linhas = texto.splitlines()
            primeira = next((linha for linha in linhas if linha.strip()), "")
            layout = identificar_layout(primeira)
            layouts[layout] += 1
            qtd_arquivo = 0

            for numero_linha, linha in enumerate(linhas, start=1):
                if not linha.strip():
                    continue
                if eh_cabecalho_ou_rodape(linha):
                    ignorados_controle += 1
                    continue
                if layout == "TXT_BARRA" and linha.count("|") == 9 and linha.split("|")[1] == "":
                    separadores_extras_corrigidos += 1

                registro, motivo = ler_campos(linha, layout)
                if motivo:
                    causas_rejeicao[motivo] += 1
                    erros.append({"arquivo": arquivo.name, "linha": numero_linha, "motivo": motivo})
                    continue

                for campo in CAMPOS_OBRIGATORIOS:
                    if not registro[campo]:
                        faltantes[campo] += 1

                registro.update({
                    "layout": layout,
                    "arquivo_origem": arquivo.name,
                    "linha_origem": numero_linha,
                })
                escritor.writerow(registro)
                qtd_arquivo += 1
                recuperados += 1

            print(f"{arquivo.name}: {qtd_arquivo} registros | {layout} | {codificacao}")

    relatorio = {
        "arquivos_encontrados": len(arquivos),
        "registros_lidos": recuperados,
        "layouts_arquivos": dict(layouts),
        "codificacoes_arquivos": dict(codificacoes),
        "linhas_de_controle_ignoradas": ignorados_controle,
        "separadores_extras_corrigidos": separadores_extras_corrigidos,
        "campos_ausentes_em_registros_lidos": dict(faltantes),
        "linhas_rejeitadas": len(erros),
        "motivos_rejeicao": dict(causas_rejeicao),
        "detalhes_rejeicao": erros,
    }
    relatorio_path = PASTA_RESULTADOS / "diagnostico_txt.json"
    relatorio_path.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 54)
    print("RESULTADO DA INGESTÃO TXT")
    print("=" * 54)
    print(f"Arquivos analisados: {len(arquivos)}")
    print(f"Registros lidos: {recuperados}")
    print(f"Linhas rejeitadas: {len(erros)}")
    print(f"Linhas de controle ignoradas: {ignorados_controle}")
    print(f"Separadores extras corrigidos: {separadores_extras_corrigidos}")
    print(f"Layouts: {dict(layouts)}")
    print(f"Codificações: {dict(codificacoes)}")
    print(f"Campos ausentes: {dict(faltantes)}")
    print(f"Saída: {destino}")
    print(f"Relatório: {relatorio_path}")


if __name__ == "__main__":
    processar_txt()
