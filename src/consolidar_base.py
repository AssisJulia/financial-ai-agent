"""Etapa 3.1 - Consolidação auditável de comprovantes.

Une os CSVs extraídos dos sistemas legados sem transformar valores, datas,
protocolos ou remover duplicatas. A validação semântica será feita em outra etapa.
Dados originais e derivados permanecem em data/processed/ (não publicar).

Executar da raiz do projeto: .\\.venv\\Scripts\\python.exe src\\consolidar_base.py
"""

from collections import Counter
from pathlib import Path
import csv
import json

ROOT = Path(__file__).resolve().parent.parent
ENTRADA = ROOT / "data" / "processed"
RESULTADOS = ROOT / "results"

ORIGENS = {
    "XML": "comprovantes_xml.csv",
    "TXT": "comprovantes_txt.csv",
    "EXCEL": "comprovantes_excel.csv",
}

# Os três leitores já excluem as contas bancárias completas.
# Conferir sempre: somente os quatro últimos dígitos são permitidos aqui.
CAMPOS_PADRAO = [
    "id_registro", "origem", "protocolo", "data", "valor",
    "fornecedor", "cnpj", "centro_custo", "forma", "via",
    "emitido_em", "conta_final4", "layout", "arquivo_origem",
    "aba_origem", "linha_origem",
]
OBRIGATORIOS_PARA_AUDITORIA = ("protocolo", "data", "valor", "fornecedor", "centro_custo")


def executar():
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    destino = ENTRADA / "comprovantes_consolidados_brutos.csv"

    for origem, nome in ORIGENS.items():
        caminho = ENTRADA / nome
        if not caminho.is_file():
            raise FileNotFoundError(f"Falta o CSV da origem {origem}: {caminho}")

    por_origem = Counter()
    ausencias = Counter()
    protocolos = Counter()
    linhas_com_ausencia = 0
    total = 0
    avisos = []

    with destino.open("w", encoding="utf-8-sig", newline="") as saida:
        escritor = csv.DictWriter(saida, fieldnames=CAMPOS_PADRAO)
        escritor.writeheader()

        for origem, nome in ORIGENS.items():
            with (ENTRADA / nome).open("r", encoding="utf-8-sig", newline="") as entrada:
                leitor = csv.DictReader(entrada)
                campos_necessarios = {
                    "protocolo", "data", "valor", "fornecedor",
                    "centro_custo", "arquivo_origem", "layout"
                }
                colunas = set(leitor.fieldnames or [])
                if not campos_necessarios.issubset(colunas):
                    raise ValueError(f"Colunas ausentes em {nome}: {sorted(campos_necessarios - colunas)}")
                # Bloqueia possíveis alterações futuras dos leitores que adicionem
                # acidentalmente campos bancários sensíveis à saída intermediária.
                sensiveis = {"conta", "conta_destino", "conta_completa", "codigo_barras", "contadestino"}
                if sensiveis & colunas:
                    raise ValueError(f"Coluna bancária sensível encontrada em {nome}; revisar antes de consolidar.")

                for indice, bruto in enumerate(leitor, start=1):
                    registro = {campo: (bruto.get(campo) or "").strip() for campo in CAMPOS_PADRAO}
                    # Caso nenhuma linha de origem tenha sido registrada no leitor XML,
                    # mantenha identificação única nesta etapa sem inventar uma linha XML.
                    registro["id_registro"] = f"{origem}-{indice:06d}"
                    registro["origem"] = origem
                    registro["conta_final4"] = registro["conta_final4"][-4:]
                    if registro["conta_final4"] and not registro["conta_final4"].isdigit():
                        registro["conta_final4"] = ""
                        avisos.append({"origem": origem, "linha_csv": indice, "motivo": "conta_final4_nao_numerica"})

                    campos_vazios = [c for c in OBRIGATORIOS_PARA_AUDITORIA if not registro[c]]
                    if campos_vazios:
                        linhas_com_ausencia += 1
                        ausencias.update(campos_vazios)
                    if registro["protocolo"]:
                        protocolos[registro["protocolo"].upper()] += 1

                    escritor.writerow(registro)
                    por_origem[origem] += 1
                    total += 1

    protocolos_repetidos = {k: v for k, v in protocolos.items() if v > 1}
    resumo = {
        "etapa": "consolidacao_bruta_sem_normalizacao",
        "total_registros": total,
        "registros_por_origem": dict(por_origem),
        "campos_ausentes": dict(ausencias),
        "linhas_com_ao_menos_um_campo_ausente": linhas_com_ausencia,
        "grupos_protocolo_repetido": len(protocolos_repetidos),
        "linhas_em_grupos_repetidos": sum(protocolos_repetidos.values()),
        "exemplos_repeticao": [
            {"protocolo": p, "ocorrencias": n}
            for p, n in sorted(protocolos_repetidos.items(), key=lambda item: (-item[1], item[0]))[:10]
        ],
        "avisos_seguranca": avisos[:20],
        "observacao": (
            "Duplicatas não removidas: uma segunda via pode representar o mesmo pagamento. "
            "Datas, valores e protocolos ainda precisam de normalização. "
            "Ausência de centro de custo ainda pode ser resolvida pelo cadastro de fornecedores."
        ),
    }
    relatorio = RESULTADOS / "diagnostico_consolidacao.json"
    relatorio.write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 55)
    print("CONSOLIDAÇÃO BRUTA")
    print("=" * 55)
    print("Registros por origem:", dict(por_origem))
    print("Total consolidado:", total)
    print("Campos ausentes:", dict(ausencias))
    print("Linhas com campos ausentes:", linhas_com_ausencia)
    print("Grupos de protocolos repetidos:", len(protocolos_repetidos))
    print("Linhas em grupos repetidos:", sum(protocolos_repetidos.values()))
    print("Arquivo consolidado:", destino)
    print("Relatório:", relatorio)
    print("\nATENÇÃO: Nenhuma duplicata foi removida e nenhum valor financeiro foi inferido.")


if __name__ == "__main__":
    executar()
