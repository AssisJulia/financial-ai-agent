"""Etapa 3.3 - Cadastro e autorização (fail-closed).

O programa ENRIQUECE comprovantes normalizados e gera diagnostico agregado.
Nao envia arquivos e nao decide a acao final do agente (que depende da busca).

Instalacao: python -m pip install openpyxl==3.1.5
Execucao: .\\.venv\\Scripts\\python.exe src\\cadastros_permissoes.py

A identidade do solicitante precisa vir dos metadados CONFIAVEIS do canal
(remetente do email, usuario autenticado Slack etc.), nunca do texto livre.
"""

from collections import Counter, defaultdict
from pathlib import Path
import csv
import json
import re
import unicodedata

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
ARQUIVO_CADASTRO = ROOT / "data" / "input" / "base_candidato" / "centros_de_custo.xlsx"
ARQUIVO_ENTRADA = ROOT / "data" / "processed" / "comprovantes_normalizados.csv"
ARQUIVO_SAIDA = ROOT / "data" / "processed" / "comprovantes_com_cadastro.csv"
ARQUIVO_RELATORIO = ROOT / "results" / "diagnostico_cadastros.json"
CC_FOLHA = "CC-RH-02"


def texto_norm(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.upper().strip().split())


def cnpj_norm(valor):
    # CNPJs da base sao FICTICIOS: comparar somente os digitos, sem checksum.
    return re.sub(r"\D", "", str(valor or ""))


def cc_norm(valor):
    return texto_norm(valor).replace(" ", "")


def _linhas(aba):
    linhas = aba.iter_rows(values_only=True)
    cabecalho = [str(c or "").strip().lower() for c in next(linhas)]
    for linha in linhas:
        if any(c is not None and str(c).strip() for c in linha):
            yield {cabecalho[i]: linha[i] for i in range(min(len(cabecalho), len(linha)))}


def _inserir_unico(destino, chave, valor, tipo):
    if not chave:
        return
    if chave in destino and destino[chave] != valor:
        raise ValueError(f"Cadastro com chave duplicada e divergente ({tipo}): {chave}")
    destino[chave] = valor


def carregar_cadastros(caminho=ARQUIVO_CADASTRO):
    if not Path(caminho).is_file():
        raise FileNotFoundError(f"Cadastro nao encontrado: {caminho}")
    wb = load_workbook(caminho, read_only=True, data_only=True)
    abas = {"centros_de_custo", "fornecedores", "solicitantes"}
    if not abas.issubset(set(wb.sheetnames)):
        raise ValueError(f"Faltam abas obrigatorias: {sorted(abas - set(wb.sheetnames))}")

    centros = {}
    for row in _linhas(wb["centros_de_custo"]):
        chave = cc_norm(row.get("codigo"))
        area = texto_norm(row.get("area_dona"))
        if not chave or not area:
            raise ValueError("Centro de custo sem codigo ou area dona")
        _inserir_unico(centros, chave, area, "centro_custo")

    fornecedor_cnpj = defaultdict(set)
    fornecedor_nome = defaultdict(set)
    for row in _linhas(wb["fornecedores"]):
        cc = cc_norm(row.get("centro_custo_padrao"))
        if cc not in centros:
            raise ValueError("Fornecedor possui CC padrao inexistente no cadastro")
        cpf = cnpj_norm(row.get("cnpj"))
        nome = texto_norm(row.get("razao_social"))
        if len(cpf) == 14:
            fornecedor_cnpj[cpf].add(cc)
        if nome:
            fornecedor_nome[nome].add(cc)

    emails = {}
    slack_ids = {}
    for row in _linhas(wb["solicitantes"]):
        area = texto_norm(row.get("area"))
        email = str(row.get("email") or "").lower().strip()
        slack = str(row.get("id_slack") or "").strip().upper()
        if not area:
            raise ValueError("Solicitante sem area cadastrada")
        if email:
            _inserir_unico(emails, email, area, "email")
        if slack:
            _inserir_unico(slack_ids, slack, area, "slack")

    wb.close()
    return {
        "centros": centros,
        "fornecedor_cnpj": dict(fornecedor_cnpj),
        "fornecedor_nome": dict(fornecedor_nome),
        "emails": emails,
        "slack_ids": slack_ids,
    }


def resolver_centro_custo(registro, cadastros):
    """Retorna (cc, area, origem, situacao). Nenhum palpite e permitido."""
    cc = cc_norm(registro.get("centro_custo_norm") or registro.get("centro_custo"))
    if cc:
        if cc in cadastros["centros"]:
            return cc, cadastros["centros"][cc], "COMPROVANTE", "OK"
        return "", "", "", "CENTRO_CUSTO_DESCONHECIDO"

    # Somente quando o comprovante nao tem CC, usa o cadastro do fornecedor.
    cpf = cnpj_norm(registro.get("cnpj_norm") or registro.get("cnpj"))
    nome = texto_norm(registro.get("fornecedor_norm") or registro.get("fornecedor"))
    if cpf:
        # Se CNPJ esta informado mas nao identifica cadastro, NAO substitua
        # silenciosamente pelo nome, pois podem se referir a fornecedores distintos.
        candidatos = cadastros["fornecedor_cnpj"].get(cpf)
        if candidatos is None:
            return "", "", "", "FORNECEDOR_CNPJ_NAO_LOCALIZADO"
        origem = "FORNECEDOR_CNPJ"
    else:
        candidatos = cadastros["fornecedor_nome"].get(nome)
        origem = "FORNECEDOR_NOME_EXATO"

    if not candidatos:
        return "", "", "", "FORNECEDOR_NAO_LOCALIZADO"
    if len(candidatos) != 1:
        return "", "", "", "FORNECEDOR_AMBIGUO"

    cc = next(iter(candidatos))
    return cc, cadastros["centros"][cc], origem, "OK"


def identificar_area_solicitante(cadastros, email=None, slack_id=None):
    """Recebe exclusivamente identificadores autenticados pelo canal."""
    email = (email or "").strip().lower()
    slack_id = (slack_id or "").strip().upper()
    areas = []
    if email:
        area = cadastros["emails"].get(email)
        if area is None:
            return "", "SOLICITANTE_NAO_CADASTRADO"
        areas.append(area)
    if slack_id:
        area = cadastros["slack_ids"].get(slack_id)
        if area is None:
            return "", "SOLICITANTE_NAO_CADASTRADO"
        areas.append(area)
    if not areas:
        return "", "IDENTIDADE_NAO_VERIFICADA"
    if len(set(areas)) > 1:
        return "", "IDENTIDADES_CONFLITANTES"
    return areas[0], "OK"


def verificar_permissao(pagamento, cadastros, *, email_autenticado=None, slack_id_autenticado=None):
    """NAO executa envio. Retorna status de controle de acesso, sem busca.

    'AUTORIZADO_POR_POLITICA' nao implica que o pedido corresponda a um
    unico pagamento, nem que seja seguro enviar antes das demais validacoes.
    """
    if pagamento.get("situacao_qualidade") == "REVISAR":
        return "BLOQUEADO", "PAGAMENTO_COM_PROBLEMA_DE_QUALIDADE"
    cc, dona, _origem, status = resolver_centro_custo(pagamento, cadastros)
    if status != "OK":
        return "BLOQUEADO", status

    area, motivo = identificar_area_solicitante(
        cadastros, email=email_autenticado, slack_id=slack_id_autenticado
    )
    if motivo != "OK":
        return "BLOQUEADO", motivo

    if cc == CC_FOLHA:
        if area not in {"RH", "FINANCAS"}:
            return "NEGADO", "FOLHA_RESTRITA_RH_FINANCAS"
        return "AUTORIZADO_POR_POLITICA", "EXCECAO_FOLHA_RH_FINANCAS"

    if area != dona:
        return "NEGADO", "AREA_NAO_DONA_DO_CC"
    return "AUTORIZADO_POR_POLITICA", "AREA_DONA_DO_CC"


def executar():
    if not ARQUIVO_ENTRADA.is_file():
        raise FileNotFoundError(f"Execute a normalizacao primeiro: {ARQUIVO_ENTRADA}")
    cadastros = carregar_cadastros()
    ARQUIVO_SAIDA.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO_RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    contagens, origens_cc, motivos = Counter(), Counter(), Counter()

    with ARQUIVO_ENTRADA.open(encoding="utf-8-sig", newline="") as origem, \
         ARQUIVO_SAIDA.open("w", encoding="utf-8-sig", newline="") as destino:
        leitor = csv.DictReader(origem)
        campos = leitor.fieldnames or []
        extras = ["cc_efetivo", "area_dona_cc", "origem_cc", "status_cadastro", "motivo_cadastro"]
        escritor = csv.DictWriter(destino, fieldnames=campos + extras)
        escritor.writeheader()
        for r in leitor:
            cc, dona, cc_origem, cc_status = resolver_centro_custo(r, cadastros)
            if r.get("situacao_qualidade") == "REVISAR":
                status, motivo = "BLOQUEADO_QUALIDADE", "REVISAR_DADOS"
            elif cc_status != "OK":
                status, motivo = "BLOQUEADO_CADASTRO", cc_status
            else:
                status, motivo = "APTO_VERIFICAR_PERMISSAO", ""
            r.update({
                "cc_efetivo": cc, "area_dona_cc": dona, "origem_cc": cc_origem,
                "status_cadastro": status, "motivo_cadastro": motivo,
            })
            escritor.writerow(r)
            contagens[status] += 1
            if cc_origem:
                origens_cc[cc_origem] += 1
            if motivo:
                motivos[motivo] += 1

    relatorio = {
        "etapa": "cadastro_sem_matching_de_pedidos_sem_envio",
        "registros_processados": sum(contagens.values()),
        "situacoes": dict(contagens),
        "origem_centro_custo": dict(origens_cc),
        "motivos_bloqueio": dict(motivos),
        "cadastros": {
            "centros_de_custo": len(cadastros["centros"]),
            "fornecedores_com_cnpj_unico": len(cadastros["fornecedor_cnpj"]),
            "solicitantes_email": len(cadastros["emails"]),
        },
        "observacoes": [
            "APTO_VERIFICAR_PERMISSAO nao significa autorizado a enviar.",
            "Permissao so pode ser checada com identidade autenticada no canal.",
            "CC-RH-02 permite somente RH e Financas, conforme politica do case.",
            "Dados individuais permanecem em data/processed/.",
        ],
    }
    ARQUIVO_RELATORIO.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=" * 56)
    print("CADASTRO E CONTROLE DE ACESSO")
    print("=" * 56)
    print("Registros:", relatorio["registros_processados"])
    print("Situacoes:", relatorio["situacoes"])
    print("Origem centro de custo:", relatorio["origem_centro_custo"])
    print("Bloqueios:", relatorio["motivos_bloqueio"])
    print("Saida privada:", ARQUIVO_SAIDA)
    print("Relatorio agregado:", ARQUIVO_RELATORIO)
    print("ATENCAO: Nenhum comprovante foi enviado.")


if __name__ == "__main__":
    executar()
