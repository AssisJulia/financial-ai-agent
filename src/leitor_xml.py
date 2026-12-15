from pathlib import Path
from collections import Counter
import xml.etree.ElementTree as ET
import csv
import json
import re

ROOT = Path(__file__).resolve().parent.parent

BASE = ROOT / "data" / "input" / "base_candidato"

PASTA_XML = BASE / "comprovantes" / "xml"

SAIDA = ROOT / "data" / "processed"
SAIDA.mkdir(parents=True, exist_ok=True)

RESULTADOS = ROOT / "results"
RESULTADOS.mkdir(exist_ok=True)


# ==========================================
# 1. PADRONIZAR OS REGISTROS
# ==========================================

def normalizar_registro(elemento, arquivo):

    if elemento.tag == "pagamento":

        segunda_via = elemento.find("segundaVia")

        registro = {
            "protocolo": elemento.findtext("protocolo"),
            "data": elemento.findtext("dataPagamento"),
            "valor": elemento.findtext("valor"),
            "fornecedor": elemento.findtext("favorecido/nome"),
            "cnpj": elemento.findtext("favorecido/cnpj"),
            "centro_custo": elemento.findtext("centroCusto"),
            "forma": elemento.findtext("tipo"),
            "via": "2" if segunda_via is not None else "1",
            "emitido_em": (
                segunda_via.get("emitidoEm", "")
                if segunda_via is not None else ""
            ),
            "layout": "XML_V1",
            "arquivo_origem": arquivo
        }

    elif elemento.tag == "Registro":

        registro = {
            "protocolo": elemento.get("protocolo"),
            "data": elemento.get("data"),
            "valor": elemento.get("vlr"),
            "fornecedor": elemento.findtext("Fav"),
            "cnpj": (
                elemento.find("Fav").get("cnpj")
                if elemento.find("Fav") is not None else ""
            ),
            "centro_custo": elemento.findtext("CC"),
            "forma": elemento.get("forma"),
            "via": elemento.get("via", "1"),
            "emitido_em": elemento.get("emitido", ""),
            "layout": "XML_V2",
            "arquivo_origem": arquivo
        }

    else:
        return None

    return {
        campo: str(valor).strip() if valor is not None else ""
        for campo, valor in registro.items()
    }


# ==========================================
# 2. RECUPERAR XMLS MALFORMADOS
# ==========================================

PADRAO_REGISTRO = re.compile(
    rb"<(pagamento|Registro)\b[^>]*>.*?</\1\s*>",
    re.DOTALL
)

PADRAO_AMPERSAND = re.compile(
    rb'&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9A-Fa-f]+);)'
)

def ler_arquivo_xml(arquivo):

    dados = arquivo.read_bytes()

    try:
        raiz = ET.fromstring(dados)

        elementos = [
            elemento
            for elemento in raiz.iter()
            if elemento.tag in ("pagamento", "Registro")
        ]

        return elementos, 0, None, 0

    except ET.ParseError as erro:

        elementos = []
        invalidos = 0
        corrigidos = 0

        for correspondencia in PADRAO_REGISTRO.finditer(dados):

            fragmento = correspondencia.group(0)

            try:
                elemento = ET.fromstring(fragmento)
                elementos.append(elemento)

            except ET.ParseError:

                # Corrige apenas caracteres & sem escape XML
                fragmento_corrigido, quantidade = (
                    PADRAO_AMPERSAND.subn(
                        b"&amp;",
                        fragmento
                    )
                )

                if quantidade == 0:
                    invalidos += 1
                    continue

                try:
                    elemento = ET.fromstring(fragmento_corrigido)
                    elementos.append(elemento)
                    corrigidos += 1

                except ET.ParseError:
                    invalidos += 1

        return elementos, invalidos, str(erro), corrigidos



# ==========================================
# 3. PROCESSAR TODOS OS ARQUIVOS
# ==========================================

def processar_xml():

    registros = []
    erros = []

    layouts = Counter()
    campos_ausentes = Counter()

    arquivos = sorted(PASTA_XML.glob("*.xml"))

    print("\nINICIANDO LEITURA DOS XMLs")
    print("=" * 50)
    total_corrigidos = 0

    for arquivo in arquivos:

        elementos, invalidos, erro, corrigidos = ler_arquivo_xml(arquivo)
        total_corrigidos += corrigidos

        if erro:

            erros.append({
                "arquivo": arquivo.name,
                "erro": erro,
                "fragmentos_invalidos": invalidos,
                "registros_recuperados": len(elementos)
            })

        for elemento in elementos:

            registro = normalizar_registro(
                elemento,
                arquivo.name
            )

            if registro is None:
                continue

            registros.append(registro)

            layouts[registro["layout"]] += 1

            for campo in [
                "protocolo",
                "data",
                "valor",
                "fornecedor",
                "centro_custo"
            ]:

                if not registro[campo]:
                    campos_ausentes[campo] += 1

        print(
            f"{arquivo.name}: "
            f"{len(elementos)} registros recuperados"
        )

    # ======================================
    # 4. SALVAR REGISTROS PADRONIZADOS
    # ======================================

    arquivo_saida = SAIDA / "comprovantes_xml.csv"

    if registros:

        with open(
            arquivo_saida,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as f:

            escritor = csv.DictWriter(
                f,
                fieldnames=registros[0].keys()
            )

            escritor.writeheader()
            escritor.writerows(registros)

    # ======================================
    # 5. RELATÓRIO DE QUALIDADE
    # ======================================

    relatorio = {
        "arquivos_processados": len(arquivos),
        "registros_recuperados": len(registros),
        "layouts": dict(layouts),
        "campos_ausentes": dict(campos_ausentes),
        "arquivos_com_erro": erros,
        "registros_corrigidos_xml": total_corrigidos
    }

    caminho_relatorio = (
        RESULTADOS / "diagnostico_xml.json"
    )

    caminho_relatorio.write_text(
        json.dumps(
            relatorio,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 50)
    print("RESULTADO DA INGESTÃO XML")
    print("=" * 50)

    print("Arquivos processados:", len(arquivos))
    print("Registros recuperados:", len(registros))
    print("Layouts:", dict(layouts))
    print("Arquivos com erro:", len(erros))
    print("Campos ausentes:", dict(campos_ausentes))
    print("Registros corrigidos:", total_corrigidos)

    print("\nBase salva em:")
    print(arquivo_saida)

    print("\nRelatório salvo em:")
    print(caminho_relatorio)


if __name__ == "__main__":
    processar_xml()