"""Etapa 4.3: busca exata e conservadora de comprovantes.

Sem IA generativa, sem verificacao de identidade, sem envio de arquivos.
Busca = apenas candidatos. A decisao final depende de politica/autorizacao.

Execute: .\\.venv\\Scripts\\python.exe src\\motor_busca.py
Entradas privadas: data/processed/{comprovantes_com_cadastro,pedidos_interpretados}.csv
Saida privada: data/processed/candidatos_busca.csv
Diagnostico agregado: results/diagnostico_busca.json
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional
import csv
import json

ROOT = Path(__file__).resolve().parent.parent
ENTRADA_PAGAMENTOS = ROOT / 'data' / 'processed' / 'comprovantes_com_cadastro.csv'
ENTRADA_PEDIDOS = ROOT / 'data' / 'processed' / 'pedidos_interpretados.csv'
SAIDA = ROOT / 'data' / 'processed' / 'candidatos_busca.csv'
RELATORIO = ROOT / 'results' / 'diagnostico_busca.json'

CHAVES = ('protocolo_norm', 'fornecedor_norm', 'cnpj_norm', 'data_norm', 'valor_norm', 'cc_efetivo')


def _unico(registros, campo):
    valores = {r.get(campo, '').strip() for r in registros if r.get(campo, '').strip()}
    return next(iter(valores)) if len(valores) == 1 else ''


@dataclass
class Pagamento:
    id: str
    registros: List[dict]
    valores: Dict[str, str]
    inconsistente: bool
    bloqueado: bool


def consolidar_pagamentos(registros):
    """Agrupa pelo protocolo; só considera cópias equivalentes sem conflito."""
    grupos = defaultdict(list)
    for r in registros:
        protocolo = r.get('protocolo_norm', '').strip()
        identificador = (protocolo or r.get('id_registro', '').strip())
        if not identificador:
            raise ValueError('Registro sem protocolo E sem id_registro')
        grupos[identificador].append(r)

    pagamentos = {}
    for pid, linhas in grupos.items():
        valores = {campo: _unico(linhas, campo) for campo in CHAVES}
        inconsistente = any(
            len({r.get(campo, '').strip() for r in linhas if r.get(campo, '').strip()}) > 1
            for campo in CHAVES
        )
        bloqueado = any(
            r.get('situacao_qualidade') == 'REVISAR' or
            r.get('status_cadastro') != 'APTO_VERIFICAR_PERMISSAO'
            for r in linhas
        )
        pagamentos[pid] = Pagamento(pid, linhas, valores, inconsistente, bloqueado)
    return pagamentos


def construir_indice(pagamentos):
    indice = {campo: defaultdict(set) for campo in ('protocolo', 'fornecedor', 'data', 'mes', 'valor')}
    for pid, p in pagamentos.items():
        v = p.valores
        if v['protocolo_norm']:
            indice['protocolo'][v['protocolo_norm']].add(pid)
        if v['fornecedor_norm']:
            indice['fornecedor'][v['fornecedor_norm']].add(pid)
        if v['data_norm']:
            indice['data'][v['data_norm']].add(pid)
            indice['mes'][v['data_norm'][5:7]].add(pid)
        if v['valor_norm']:
            indice['valor'][v['valor_norm']].add(pid)
    return indice


def buscar_pedido(pedido, pagamentos, indice):
    """Localiza candidatos, NAO toma acao de enviar/pedir/escalar.

    Interseccao usa apenas pistas exatas. Aproximacao monetaria e anotada,
    nunca equivale a uma confirmacao do valor.
    """
    protocolo = pedido.get('protocolo_pedido', '').strip()
    fornecedor = pedido.get('fornecedor_candidato', '').strip()
    data = pedido.get('data_pagamento_pedida', '').strip()
    mes = pedido.get('mes_referencia', '').strip()
    valor = pedido.get('valor_pedido', '').strip()
    status_valor = pedido.get('status_valor', '').strip()
    status_data = pedido.get('status_data', '').strip()

    if status_data in {'INVALIDA', 'ANO_NAO_IDENTIFICADO', 'RELATIVA_SEM_DATA_PEDIDO'}:
        return {'status_busca': 'PISTA_DATA_INSEGURA', 'pagamentos': [], 'filtros': [],
                'observacao': 'Data nao confiavel; solicitar esclarecimento antes de vincular pagamento.'}

    filtros = []
    if protocolo:
        filtros.append(('protocolo', protocolo))
    if fornecedor:
        filtros.append(('fornecedor', fornecedor))
    if data:
        filtros.append(('data', data))
    elif mes:
        filtros.append(('mes', mes))
    if valor and status_valor == 'EXATO':
        filtros.append(('valor', valor))

    if not filtros:
        return {'status_busca': 'PISTAS_INSUFICIENTES', 'pagamentos': [], 'filtros': [],
                'observacao': 'Nenhuma pista exata para consultar.'}

    colecoes = [indice[campo].get(chave, set()) for campo, chave in filtros]
    ids = set.intersection(*colecoes) if colecoes else set()

    if not ids and protocolo and indice['protocolo'].get(protocolo):
        return {'status_busca': 'CONFLITO_DE_PISTAS', 'pagamentos': [], 'filtros': [c for c, _ in filtros],
                'observacao': 'Protocolo existe, mas outros dados do pedido nao coincidem.'}
    if not ids:
        return {'status_busca': 'SEM_CORRESPONDENCIA_EXATA', 'pagamentos': [], 'filtros': [c for c, _ in filtros],
                'observacao': 'Nenhum registro coincide com todas as pistas exatas.'}

    candidatos = [pagamentos[i] for i in sorted(ids)]
    if len(candidatos) > 1:
        status = 'MULTIPLOS_PAGAMENTOS'
    elif candidatos[0].inconsistente:
        status = 'REGISTROS_CONFLITANTES'
    elif candidatos[0].bloqueado:
        status = 'UNICO_COM_RESTRICAO_CADASTRO_OU_QUALIDADE'
    elif not protocolo and not fornecedor:
        status = 'UNICO_SEM_FORNECEDOR_CONFIRMADO'
    else:
        status = 'UM_CANDIDATO_VALIDO_PARA_CONFERENCIA'

    return {'status_busca': status, 'pagamentos': candidatos,
            'filtros': [c for c, _ in filtros],
            'observacao': ('Valor aproximado nao foi utilizado como filtro exato.'
                           if status_valor.startswith('APROXIMADO') else '')}


def executar():
    for caminho in (ENTRADA_PAGAMENTOS, ENTRADA_PEDIDOS):
        if not caminho.is_file():
            raise FileNotFoundError(f'Entrada nao encontrada: {caminho}')

    with ENTRADA_PAGAMENTOS.open(encoding='utf-8-sig', newline='') as f:
        pagamentos = consolidar_pagamentos(csv.DictReader(f))
    indice = construir_indice(pagamentos)
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    resumo = Counter()
    linhas = 0
    with ENTRADA_PEDIDOS.open(encoding='utf-8-sig', newline='') as entrada, \
         SAIDA.open('w', encoding='utf-8-sig', newline='') as saida:
        campos = ['id_pedido', 'status_busca', 'quantidade_pagamentos',
                  'quantidade_registros_origem', 'filtros_utilizados',
                  'protocolo_unico_candidato', 'observacao']
        writer = csv.DictWriter(saida, fieldnames=campos)
        writer.writeheader()
        for pedido in csv.DictReader(entrada):
            result = buscar_pedido(pedido, pagamentos, indice)
            candidatos = result['pagamentos']
            writer.writerow({
                'id_pedido': pedido['id_pedido'],
                'status_busca': result['status_busca'],
                'quantidade_pagamentos': len(candidatos),
                'quantidade_registros_origem': sum(len(p.registros) for p in candidatos),
                'filtros_utilizados': '|'.join(result['filtros']),
                'protocolo_unico_candidato': (
                    candidatos[0].valores['protocolo_norm'] if len(candidatos) == 1 else ''),
                'observacao': result['observacao'],
            })
            resumo[result['status_busca']] += 1
            linhas += 1

    relatorio = {
        'etapa': 'busca_deterministica_de_candidatos_sem_autorizacao',
        'pagamentos_logicos_indexados': len(pagamentos),
        'grupos_com_dados_conflitantes': sum(p.inconsistente for p in pagamentos.values()),
        'pagamentos_logicos_com_restricao': sum(p.bloqueado for p in pagamentos.values()),
        'pedidos_processados': linhas,
        'situacoes_busca': dict(resumo),
        'importante': [
            'NAO sao decisoes finais de enviar/pedir/escalar.',
            'Nenhuma politica de acesso foi aplicada nesta etapa.',
            'Registros com protocolo repetido e dados divergentes sao sinalizados.',
            'Correspondencia exata nao comprova identidade nem permissao.',
            'Fornecedores nao reconhecidos e valores aproximados exigem outra etapa de interpretacao.',
            'Detalhes individuais permanecem em data/processed/.',
        ],
    }
    RELATORIO.write_text(json.dumps(relatorio, indent=2, ensure_ascii=False), encoding='utf-8')
    print('=' * 56)
    print('BUSCA CONSERVADORA DE CANDIDATOS')
    print('=' * 56)
    print('Pagamentos logicos indexados:', len(pagamentos))
    print('Grupos com dados conflitantes:', relatorio['grupos_com_dados_conflitantes'])
    print('Pedidos processados:', linhas)
    print('Situacoes:', dict(resumo))
    print('Saida PRIVADA:', SAIDA)
    print('Diagnostico agregado:', RELATORIO)
    print('ATENCAO: NENHUM comprovante foi autorizado ou enviado.')
    return relatorio


if __name__ == '__main__':
    executar()
