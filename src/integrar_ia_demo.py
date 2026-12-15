"""Demonstração fim a fim com pistas de IA já geradas.

SEM novas chamadas à API e SEM usar comprovantes/pedidos do case.
Entrada: data/processed/pistas_ia_demo.csv (3 saídas sintéticas de Groq)
Saída: results/diagnostico_fluxo_ia_demo.json (somente exemplos sintéticos)

Fluxo: valida pistas -> normalização determinística -> busca -> política -> ação.
A flag de ambiguidade do LLM não é fonte de verdade: há uma trava local.
"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

from ia_semantica_groq import DEMO, validar_extracao, normalizar_comparacao
from interpretar_pedidos import (
    extrair_data, extrair_valor, extrair_protocolo, extrair_fornecedor,
    catalogo_fornecedores,
)
from motor_busca import consolidar_pagamentos, construir_indice
from decidir_atendimento import decidir

ROOT = Path(__file__).resolve().parent.parent
ENTRADA = ROOT / 'data' / 'processed' / 'pistas_ia_demo.csv'
RELATORIO = ROOT / 'results' / 'diagnostico_fluxo_ia_demo.json'

# TODO: estes são exemplos 100% fictícios, sem relação com a base original.
CENTROS = {'CC-MKT-01': 'MARKETING', 'CC-RH-02': 'RH'}
CADASTROS = {
    'centros': CENTROS,
    'fornecedor_cnpj': {}, 'fornecedor_nome': {},
    'emails': {},
    # Identidades sintéticas, usadas apenas para simular canais autenticados.
    'slack_ids': {'UMKT-DEMO': 'MARKETING', 'URH-DEMO': 'RH', 'UOUTRO-DEMO': 'TECH'},
}
NOMES_FORNECEDORES = ['VANGUARDA TECNOLOGIA LTDA', 'FORNECEDOR EXEMPLO LTDA']


def registro_fake(id_registro, protocolo, fornecedor, data, valor, cc, arquivo):
    return {
        'id_registro': id_registro, 'protocolo_norm': protocolo,
        'fornecedor': fornecedor, 'fornecedor_norm': fornecedor,
        'data_norm': data, 'valor_norm': valor,
        'centro_custo_norm': cc, 'cc_efetivo': cc,
        'area_dona_cc': CENTROS[cc],
        'situacao_qualidade': 'NORMALIZADO',
        'status_cadastro': 'APTO_VERIFICAR_PERMISSAO',
        'via_norm': '1', 'arquivo_origem': arquivo,
        'emitido_em_norm': '',
    }


REGISTROS_FAKE = [
    registro_fake('SINT-1', 'PAG-2026-000111', 'VANGUARDA TECNOLOGIA LTDA',
                  '2026-05-14', '8200.00', 'CC-MKT-01', 'demo_maio.xml'),
    registro_fake('SINT-2', 'PAG-2026-000222', 'FOLHA SINTETICA',
                  '2026-06-05', '5000.00', 'CC-RH-02', 'demo_folha.xml'),
    registro_fake('SINT-3', 'PAG-2026-000123', 'FORNECEDOR EXEMPLO LTDA',
                  '2026-03-15', '2300.00', 'CC-MKT-01', 'demo_protocolo.xml'),
]

# Identidades confiáveis são supridas pelo cenário sintético; NÃO pela IA.
SOLICITANTES_DEMO = {'DEMO-1': 'UMKT-DEMO', 'DEMO-2': 'URH-DEMO', 'DEMO-3': 'UMKT-DEMO'}


PADRAO_INCERTEZA = re.compile(
    r'\b(?:uns?|aproximadamente|aproximado|cerca de|por volta de|'
    r'mais ou menos|acho|talvez|nao sei|nao lembro)\b'
)


def verificar_incerteza(texto, pistas, status_data):
    """Trava local: nunca confiar só na resposta booleana do LLM."""
    t = normalizar_comparacao(texto)
    return bool(
        pistas['ambiguidade'] or PADRAO_INCERTEZA.search(t) or
        status_data in {'MES_APENAS', 'MES_ANO_APENAS', 'ANO_NAO_IDENTIFICADO'}
    )


def construir_pedido(id_pedido, texto_original, pistas, solicitante_id):
    """Somente pistas LITERAIS verificadas alimentam o parser determinístico."""
    validar_extracao(pistas, texto_original)

    catalogo = catalogo_fornecedores(NOMES_FORNECEDORES)
    nome, status_nome = extrair_fornecedor(pistas['fornecedor_mencionado'], catalogo)
    data, mes, status_data = extrair_data(pistas['data_mencionada'], '2026-07-01T12:00:00-03:00')
    valor, status_valor = extrair_valor(pistas['valor_mencionado'])
    protocolo = extrair_protocolo(pistas['protocolo_mencionado'])

    # Mês ou valor aproximado nunca são tratados como fatos exatos.
    flag_incerteza = verificar_incerteza(texto_original, pistas, status_data)
    pedido = {
        'id_pedido': id_pedido, 'canal': 'SLACK',
        'tipo_identificador': 'SLACK_ID_EXPORTADO',
        'identificador_canal': solicitante_id,
        'protocolo_pedido': protocolo,
        'fornecedor_candidato': nome if status_nome == 'EXATO_CADASTRO' else '',
        'data_pagamento_pedida': data, 'mes_referencia': mes,
        'status_data': status_data, 'valor_pedido': valor,
        'status_valor': status_valor,
        'tipo_solicitacao': pistas['tipo_solicitacao'],
    }
    return pedido, flag_incerteza


def decidir_com_trava(pedido, incerteza, pagamentos, indice, cadastros):
    """Usa o motor existente; incerteza NUNCA aumenta permissão de acesso."""
    decisao = decidir(pedido, pagamentos, indice, cadastros)
    if incerteza and decisao['acao'] == 'enviar':
        # Só reduz permissividade — jamais troca 'escalar' por 'pedir'.
        decisao = {
            'id_pedido': pedido['id_pedido'], 'acao': 'pedir_informacao',
            'protocolo': '', 'arquivo': '',
            'justificativa': 'Solicitação contém informação aproximada ou temporalmente imprecisa.',
            'resposta_rascunho': 'Olá! Para evitar identificar o comprovante errado, pode confirmar os dados exatos do pagamento?',
        }
    return decisao


def executar(arquivo=ENTRADA, relatorio=RELATORIO):
    if not arquivo.is_file():
        raise FileNotFoundError('Execute antes: src/ia_semantica_groq.py --demo')
    texto_por_id = dict(DEMO)
    pagamentos = consolidar_pagamentos(REGISTROS_FAKE)
    indice = construir_indice(pagamentos)
    resultados = []
    with arquivo.open(encoding='utf-8-sig', newline='') as f:
        linhas = list(csv.DictReader(f))
    if len(linhas) != 3 or {l['id_pedido'] for l in linhas} != set(texto_por_id):
        raise ValueError('O arquivo da demonstração deve conter exatamente DEMO-1, DEMO-2, DEMO-3.')
    for linha in linhas:
        id_pedido = linha['id_pedido']
        if linha['status'] != 'VALIDADO_PARA_CONFERENCIA':
            raise ValueError(f'{id_pedido}: resultado LLM não validado; interrompido sem envio.')
        pistas = {
            'tipo_solicitacao': linha['tipo_solicitacao'],
            'fornecedor_mencionado': linha['fornecedor_mencionado'],
            'valor_mencionado': linha['valor_mencionado'],
            'data_mencionada': linha['data_mencionada'],
            'protocolo_mencionado': linha['protocolo_mencionado'],
            'ambiguidade': linha['ambiguidade'].lower() == 'true',
        }
        pedido, incerteza = construir_pedido(
            id_pedido, texto_por_id[id_pedido], pistas, SOLICITANTES_DEMO[id_pedido]
        )
        decisao = decidir_com_trava(pedido, incerteza, pagamentos, indice, CADASTROS)
        resultados.append({
            'id_pedido': id_pedido,
            'ambiguidade_llm': pistas['ambiguidade'],
            'incerteza_detectada_localmente': incerteza,
            'acao_simulada': decisao['acao'],
            'protocolo_sintetico': decisao['protocolo'],
            'arquivo_sintetico': decisao['arquivo'],
        })
        print(f"{id_pedido}: acao={decisao['acao']} | incerteza_local={incerteza}")

    relatorio.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        'etapa': 'integracao_ia_busca_autorizacao_apenas_sintetica',
        'execucao_api_adicional': False,
        'pedidos': len(resultados),
        'acoes': dict(Counter(r['acao_simulada'] for r in resultados)),
        'resultados_sinteticos': resultados,
        'avisos': [
            'Pagamentos e solicitantes usados aqui são exclusivamente fictícios.',
            'Sem envio real; enviar é apenas decisão simulada.',
            'Nenhum arquivo do case nem predicoes.csv é alterado.',
            'Não é resultado de acurácia nos pedidos da base real.',
        ],
    }
    relatorio.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    print('Integração sintética concluída. Relatório:', relatorio)
    return payload


if __name__ == '__main__':
    executar()
