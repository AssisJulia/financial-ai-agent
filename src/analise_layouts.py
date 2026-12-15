from pathlib import Path
from collections import Counter
import json
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent

BASE = ROOT / "data" / "input" / "base_candidato"

# ======================================
# 1. DIAGNÓSTICO XML
# ======================================

xml_tipos = Counter()
xml_erros = []

pasta_xml = BASE / "comprovantes" / "xml"

for arquivo in sorted(pasta_xml.glob("*.xml")):

    try:
        raiz = ET.parse(arquivo).getroot()

        xml_tipos.update(
            elemento.tag
            for elemento in raiz.iter()
            if elemento.tag in ("pagamento", "Registro")
        )

    except ET.ParseError as erro:

        xml_erros.append({
            "arquivo": arquivo.name,
            "erro": str(erro)
        })


# ======================================
# 2. DIAGNÓSTICO TXT
# ======================================

txt_layouts = Counter()
txt_codificacoes = Counter()

pasta_txt = BASE / "comprovantes" / "txt"

for arquivo in sorted(pasta_txt.glob("*.txt")):

    dados = arquivo.read_bytes()

    try:
        texto = dados.decode("utf-8-sig")
        codificacao = "UTF-8"

    except UnicodeDecodeError:
        texto = dados.decode("cp1252")
        codificacao = "Windows-1252"

    txt_codificacoes[codificacao] += 1

    primeira_linha = next(
        (
            linha
            for linha in texto.splitlines()
            if linha.strip()
        ),
        ""
    )

    if ";" in primeira_linha:
        layout = "delimitado_ponto_virgula"

    elif "|" in primeira_linha:
        layout = "delimitado_barra"

    else:
        layout = "largura_fixa"

    txt_layouts[layout] += 1


# ======================================
# 3. RELATÓRIO DE QUALIDADE
# ======================================

relatorio = {
    "xml": {
        "arquivos": len(list(pasta_xml.glob("*.xml"))),
        "registros_lidos_em_arquivos_validos": dict(xml_tipos),
        "arquivos_com_erro": xml_erros
    },
    "txt": {
        "layouts": dict(txt_layouts),
        "codificacoes": dict(txt_codificacoes)
    }
}

print("\n===== DIAGNÓSTICO XML =====")

print("Arquivos:", relatorio["xml"]["arquivos"])
print("Layouts:", dict(xml_tipos))
print("Arquivos com erro:", len(xml_erros))

print("\n===== DIAGNÓSTICO TXT =====")

print("Layouts:", dict(txt_layouts))
print("Codificações:", dict(txt_codificacoes))


# Salvar relatório

saida = ROOT / "results"
saida.mkdir(exist_ok=True)

arquivo_saida = saida / "diagnostico_layouts.json"

arquivo_saida.write_text(
    json.dumps(relatorio, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

print("\nRelatório salvo em:")
print(arquivo_saida)