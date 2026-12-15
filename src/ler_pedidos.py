r"""Etapa 4.1 — unificacao dos pedidos (sem decidir envio).

Executar na raiz do projeto:
    .\.venv\Scripts\python.exe src\ler_pedidos.py

Entradas: data/input/base_candidato/pedidos/{pedidos.csv,slack_export.json,emails/*.eml}
Saidas privadas: data/processed/pedidos_unificados.csv
Relatorio agregado: results/diagnostico_pedidos.json

IMPORTANTE: os identificadores nos arquivos do case sao metadados de uma base
sintetica, NAO prova de autenticacao. Em producao, autenticar remetentes por
conectores confiaveis (Slack, e-mail corporativo, importacao de CSV controlada).
"""

from collections import Counter
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
import csv
import json
import re

ROOT = Path(__file__).resolve().parent.parent
PASTA_PEDIDOS = ROOT / "data" / "input" / "base_candidato" / "pedidos"
ARQUIVO_SAIDA = ROOT / "data" / "processed" / "pedidos_unificados.csv"
RELATORIO_SAIDA = ROOT / "results" / "diagnostico_pedidos.json"

CAMPOS = [
    "id_pedido", "canal", "data_hora", "tipo_identificador",
    "identificador_canal", "nome_exibido", "area_informada",
    "assunto", "texto", "arquivo_origem",
]
FUSO_CASE = timezone(timedelta(hours=-3))  # Datas ficticias do case: 2026 / Sao Paulo
PADRAO_ID = re.compile(r"^PED-\d{4}$")


def limpar_espacos(texto):
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def ler_csv(caminho):
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f)
        obrigatorias = {"id_pedido", "email", "texto"}
        if not obrigatorias.issubset(set(leitor.fieldnames or [])):
            raise ValueError(f"CSV sem colunas obrigatorias: {obrigatorias}")
        for r in leitor:
            yield {
                "id_pedido": limpar_espacos(r.get("id_pedido")),
                "canal": "CSV",
                "data_hora": limpar_espacos(r.get("data_hora")),
                "tipo_identificador": "EMAIL_DECLARADO_CSV",
                "identificador_canal": limpar_espacos(r.get("email")).lower(),
                "nome_exibido": limpar_espacos(r.get("solicitante")),
                "area_informada": limpar_espacos(r.get("area")),
                "assunto": "",
                "texto": limpar_espacos(r.get("texto")),
                "arquivo_origem": caminho.name,
            }


def data_slack(ts):
    if ts in (None, ""):
        return ""
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(
            FUSO_CASE
        ).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError, TypeError):
        return ""


def ler_slack(caminho):
    with caminho.open(encoding="utf-8-sig") as f:
        objeto = json.load(f)
    if not isinstance(objeto, dict) or not isinstance(objeto.get("messages"), list):
        raise ValueError("Slack: estrutura 'messages' ausente ou invalida")
    for r in objeto["messages"]:
        if not isinstance(r, dict):
            raise ValueError("Slack: mensagem nao e um objeto")
        yield {
            "id_pedido": limpar_espacos(r.get("pedido_id")),
            "canal": "SLACK",
            "data_hora": data_slack(r.get("ts")),
            "tipo_identificador": "SLACK_ID_EXPORTADO",
            "identificador_canal": limpar_espacos(r.get("user")).upper(),
            "nome_exibido": limpar_espacos(r.get("user_name")),
            "area_informada": "",  # O nome exibido no Slack nao define a permissao.
            "assunto": "",
            "texto": limpar_espacos(r.get("text")),
            "arquivo_origem": caminho.name,
        }


def data_email(valor):
    if not valor:
        return ""
    try:
        dt = parsedate_to_datetime(str(valor))
        if dt.tzinfo is None:
            return dt.isoformat(timespec="seconds")
        return dt.astimezone(FUSO_CASE).isoformat(timespec="seconds")
    except (ValueError, TypeError, IndexError):
        return ""


def ler_emails(pasta):
    for caminho in sorted(pasta.glob("*.eml")):
        with caminho.open("rb") as f:
            mensagem = BytesParser(policy=policy.default).parse(f)
        parte = mensagem.get_body(preferencelist=("plain",))
        # Nao converter HTML implicitamente em texto; caso nao haja versao
        # plain, o pedido fica sem corpo e a anomalia e contabilizada.
        texto = parte.get_content() if parte is not None else ""
        endereco = parseaddr(str(mensagem.get("From", "")))[1].strip().lower()
        nome = parseaddr(str(mensagem.get("From", "")))[0].strip()
        yield {
            "id_pedido": caminho.stem,
            "canal": "EMAIL",
            "data_hora": data_email(mensagem.get("Date")),
            "tipo_identificador": "EMAIL_REMETENTE_EXPORTADO",
            "identificador_canal": endereco,
            "nome_exibido": nome,
            "area_informada": "",  # Assinatura do e-mail nao valida area.
            "assunto": limpar_espacos(mensagem.get("Subject")),
            "texto": limpar_espacos(texto),
            "arquivo_origem": caminho.name,
        }


def processar(pasta=PASTA_PEDIDOS, arquivo_saida=ARQUIVO_SAIDA, relatorio_saida=RELATORIO_SAIDA):
    pasta = Path(pasta)
    caminhos = [pasta / "pedidos.csv", pasta / "slack_export.json", pasta / "emails"]
    if not caminhos[0].is_file() or not caminhos[1].is_file() or not caminhos[2].is_dir():
        raise FileNotFoundError(f"Dados de pedidos incompletos em {pasta}")

    registros = []
    for gerador in (ler_csv(caminhos[0]), ler_slack(caminhos[1]), ler_emails(caminhos[2])):
        registros.extend(gerador)

    ids = [r["id_pedido"] for r in registros]
    repetidos = [k for k, n in Counter(ids).items() if n > 1]
    invalidos = [k for k in ids if not PADRAO_ID.fullmatch(k)]
    if repetidos or invalidos:
        raise ValueError(
            f"Ids de pedido inconsistentes: {len(repetidos)} repetidos, "
            f"{len(invalidos)} invalidos. Arquivo nao gerado."
        )

    contagens = Counter(r["canal"] for r in registros)
    ausencias = Counter()
    for r in registros:
        for campo in ("data_hora", "identificador_canal", "texto"):
            if not r[campo]:
                ausencias[campo] += 1

    # Qualquer desvio de contagem deve ser investigado antes do matching.
    if len(registros) != 8000 or contagens != Counter({"CSV": 3000, "SLACK": 3000, "EMAIL": 2000}):
        raise ValueError(f"Quantidade de pedidos diverge do enunciado: {dict(contagens)}")

    arquivo_saida = Path(arquivo_saida)
    relatorio_saida = Path(relatorio_saida)
    arquivo_saida.parent.mkdir(parents=True, exist_ok=True)
    relatorio_saida.parent.mkdir(parents=True, exist_ok=True)

    with arquivo_saida.open("w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS)
        escritor.writeheader()
        escritor.writerows(registros)

    relatorio = {
        "etapa": "ingestao_pedidos_sem_matching_sem_envio",
        "total_pedidos": len(registros),
        "pedidos_por_canal": dict(contagens),
        "ids_unicos": len(set(ids)),
        "campos_ausentes": dict(ausencias),
        "observacoes": [
            "Nenhum comprovante foi pesquisado, autorizado ou enviado nesta etapa.",
            "Area e nome informados nos arquivos nao sao usados para autorizar.",
            "Identificadores da base ficticia nao comprovam autenticacao real.",
            "No ambiente produtivo, validar origem/autenticidade dos conectores antes do controle de acesso.",
            "A data de CSV foi preservada como fornecida. Slack e EML com fuso convertido a -03:00 para o case de 2026.",
        ],
    }
    relatorio_saida.write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("=" * 58)
    print("UNIFICACAO DOS PEDIDOS")
    print("=" * 58)
    print("Total de pedidos:", len(registros))
    print("Por canal:", dict(contagens))
    print("Ids unicos:", len(set(ids)))
    print("Campos ausentes:", dict(ausencias))
    print("Base privada:", arquivo_saida)
    print("Relatorio agregado:", relatorio_saida)
    print("ATENCAO: Nenhum comprovante foi liberado para envio.")
    return relatorio


if __name__ == "__main__":
    processar()
