"""Ingestão auditável dos arquivos XLSX.

Lê todas as abas, descobre cabeçalhos que mudam de posição e ordem,
preserva a origem do registro e NÃO exporta dados bancários completos.
Não toma decisões de autorização e não altera datas/valores duvidosos.

Uso: python src/leitor_excel.py
Dependência: openpyxl>=3.1
"""

from collections import Counter
from datetime import date, datetime
from pathlib import Path
import csv
import json
import re
import unicodedata

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

ROOT = Path(__file__).resolve().parent.parent
PASTA_EXCEL = ROOT / "data" / "input" / "base_candidato" / "comprovantes" / "excel"
SAIDA = ROOT / "data" / "processed"
RESULTADOS = ROOT / "results"

CAMPOS = (
    "protocolo", "data", "valor", "fornecedor", "cnpj", "centro_custo",
    "forma", "via", "conta_final4", "layout", "arquivo_origem",
    "aba_origem", "linha_origem",
)
OBRIGATORIOS = ("protocolo", "data", "valor", "fornecedor", "centro_custo")


def texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, (date, datetime)):
        return valor.date().isoformat() if isinstance(valor, datetime) else valor.isoformat()
    return str(valor).strip()


def chave(cabecalho):
    """Normaliza rótulos dos cabeçalhos, não os dados financeiros."""
    s = unicodedata.normalize("NFKD", texto(cabecalho))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def campo_de_cabecalho(rotulo):
    s = chave(rotulo)
    aliases = {
        "protocolo": {"protocolo", "id", "id pagamento", "id do pagamento"},
        "data": {"data", "data pagamento", "dt pagamento", "dt pagto", "data pgto"},
        "valor": {"valor", "valor r", "valor pago", "vlr"},
        "fornecedor": {"fornecedor", "favorecido", "beneficiario", "razao social"},
        "cnpj": {"cnpj", "cnpj cpf", "cpf cnpj"},
        "centro_custo": {"centro custo", "centro de custo", "c custo", "cc"},
        "forma": {"forma", "forma de pagamento", "meio de pagamento", "tipo pagamento", "tipo"},
        "conta": {"conta destino", "conta de destino", "dados bancarios", "conta bancaria", "destino"},
        "via": {"via", "emissao", "segunda via"},
    }
    for campo, opcoes in aliases.items():
        if s in opcoes:
            return campo
    return None


def identificar_cabecalho(linhas_iniciais):
    for numero, linha in enumerate(linhas_iniciais, start=1):
        mapa = {}
        for posicao, rotulo in enumerate(linha):
            campo = campo_de_cabecalho(rotulo)
            if campo and campo not in mapa:
                mapa[campo] = posicao
        if len(mapa) >= 7 and {"protocolo", "valor", "data"}.issubset(mapa):
            return numero, mapa
    return None, {}


def data_excel(valor, epoca):
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        try:
            convertido = from_excel(valor, epoch=epoca)
            if isinstance(convertido, datetime):
                return convertido.date().isoformat()
        except (ValueError, OverflowError, TypeError):
            pass
    # Preserva datas textuais originais; validação será na consolidação.
    return texto(valor)


def via_padronizada(valor):
    s = texto(valor).lower()
    if not s:
        return ""
    if s.startswith("1") or s in {"original", "primeira via"}:
        return "1"
    if s.startswith("2") or s in {"segunda via", "2a via"}:
        return "2"
    return texto(valor)  # não adivinha outros valores


def conta_final4(conta, forma):
    """Não guarda código de barras ou conta completa."""
    s, f = texto(conta), chave(forma)
    if not s or s.upper().startswith("BOL:") or "bol" in f:
        return ""
    digitos = re.sub(r"\D", "", s)
    return digitos[-4:] if len(digitos) >= 4 else ""


def processar_excel():
    arquivos = sorted(PASTA_EXCEL.glob("*.xlsx"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum XLSX em {PASTA_EXCEL}")
    SAIDA.mkdir(parents=True, exist_ok=True)
    RESULTADOS.mkdir(parents=True, exist_ok=True)

    contador = 0
    faltantes = Counter()
    por_arquivo = {}
    abas_ignoradas = []
    falhas = []
    origem = SAIDA / "comprovantes_excel.csv"

    with origem.open("w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS)
        escritor.writeheader()

        for arquivo in arquivos:
            qtd_arquivo = 0
            wb = None
            try:
                wb = load_workbook(arquivo, read_only=True, data_only=True)
                for ws in wb.worksheets:
                    linhas = ws.iter_rows(values_only=True)
                    amostra = []
                    for _ in range(12):
                        try:
                            amostra.append(next(linhas))
                        except StopIteration:
                            break

                    numero_cabecalho, mapa = identificar_cabecalho(amostra)
                    if numero_cabecalho is None:
                        abas_ignoradas.append({"arquivo": arquivo.name, "aba": ws.title,
                                               "motivo": "cabecalho_nao_identificado"})
                        continue

                    # A amostra contém linhas após o cabeçalho que devem ser processadas.
                    linhas_restantes = (
                        (i, linha) for i, linha in enumerate(amostra, start=1)
                        if i > numero_cabecalho
                    )
                    from itertools import chain
                    todas = chain(linhas_restantes,
                                  enumerate(linhas, start=len(amostra) + 1))

                    for numero_linha, linha in todas:
                        def pegar(nome):
                            pos = mapa.get(nome)
                            return linha[pos] if pos is not None and pos < len(linha) else None

                        dados = {nome: pegar(nome) for nome in mapa}
                        preenchidos = sum(bool(texto(v)) for v in dados.values())
                        if preenchidos < 3:
                            continue  # linha vazia, título/rodapé (não é registro aproveitável)

                        forma = texto(pegar("forma"))
                        registro = {
                            "protocolo": texto(pegar("protocolo")),
                            "data": data_excel(pegar("data"), wb.epoch),
                            "valor": texto(pegar("valor")),
                            "fornecedor": texto(pegar("fornecedor")),
                            "cnpj": texto(pegar("cnpj")),
                            "centro_custo": texto(pegar("centro_custo")),
                            "forma": forma,
                            "via": via_padronizada(pegar("via")),
                            "conta_final4": conta_final4(pegar("conta"), forma),
                            "layout": "EXCEL",
                            "arquivo_origem": arquivo.name,
                            "aba_origem": ws.title,
                            "linha_origem": numero_linha,
                        }
                        for nome in OBRIGATORIOS:
                            if not registro[nome]:
                                faltantes[nome] += 1
                        escritor.writerow(registro)
                        contador += 1
                        qtd_arquivo += 1
            except Exception as erro:
                falhas.append({"arquivo": arquivo.name, "erro": f"{type(erro).__name__}: {erro}"})
            finally:
                if wb is not None:
                    wb.close()
            por_arquivo[arquivo.name] = qtd_arquivo
            print(f"{arquivo.name}: {qtd_arquivo} registros")

    relatorio = {
        "arquivos_encontrados": len(arquivos),
        "registros_lidos": contador,
        "registros_por_arquivo": por_arquivo,
        "arquivos_sem_registros": [nome for nome, qtd in por_arquivo.items() if qtd == 0],
        "campos_ausentes": dict(faltantes),
        "abas_ignoradas": abas_ignoradas,
        "falhas_leitura": falhas,
        "aviso": "Datas textuais e valores monetários ainda exigem validação na consolidação.",
    }
    caminho = RESULTADOS / "diagnostico_excel.json"
    caminho.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + "=" * 54)
    print("RESULTADO DA INGESTÃO EXCEL")
    print("=" * 54)
    print("Arquivos encontrados:", len(arquivos))
    print("Registros lidos:", contador)
    print("Campos ausentes:", dict(faltantes))
    print("Abas ignoradas:", len(abas_ignoradas))
    print("Falhas de leitura:", len(falhas))
    zerados = [nome for nome, qtd in por_arquivo.items() if qtd == 0]
    if zerados:
        print("ATENÇÃO: arquivos sem registros:", zerados)
    else:
        print("Nenhum arquivo com zero registros.")
    print("Saída:", origem)
    print("Relatório:", caminho)


if __name__ == "__main__":
    processar_excel()
