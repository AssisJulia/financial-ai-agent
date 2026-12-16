"""Etapa 4.4: politica e decisao de atendimento (sem envio real).

Entradas privadas:
  data/processed/comprovantes_com_cadastro.csv
  data/processed/pedidos_interpretados.csv
Saidas privadas:
  data/processed/decisoes_preliminares.csv
Relatorio agregado:
  results/diagnostico_decisoes.json

IMPORTANTE: Esta etapa e um motor deterministico e NAO e, isoladamente,
  um agente com IA. Uma camada de interpretacao semantica sera adicionada
  posteriormente, sem delegar autorizacao e envio ao LLM.
"""

from collections import Counter
from pathlib import Path
from decimal import Decimal, InvalidOperation
import csv
import json

from cadastros_permissoes import (
    carregar_cadastros, identificar_area_solicitante, verificar_permissao, CC_FOLHA
)
from motor_busca import consolidar_pagamentos, construir_indice, buscar_pedido

ROOT = Path(__file__).resolve().parent.parent
PAGAMENTOS = ROOT / 'data' / 'processed' / 'comprovantes_com_cadastro.csv'
PEDIDOS = ROOT / 'data' / 'processed' / 'pedidos_interpretados.csv'
SAIDA = ROOT / 'data' / 'processed' / 'decisoes_preliminares.csv'
RELATORIO = ROOT / 'results' / 'diagnostico_decisoes.json'

CAMPOS = ['id_pedido', 'acao', 'protocolo', 'arquivo', 'justificativa', 'resposta_rascunho']


def _resposta(acao, motivo, pagamento=None, registro=None):
    if acao == 'enviar':
        # Nunca incluir conta bancaria ou codigo de barras; apenas dados necessarios.
        d = pagamento.valores
        fornecedor = (registro.get('fornecedor') or d.get('fornecedor_norm') or 'o fornecedor').strip()
        data = d.get('data_norm', '')
        valor = d.get('valor_norm', '')
        protocolo = d.get('protocolo_norm', '')
        return (f'Olá! Localizei o comprovante de {fornecedor}, referente ao pagamento de '
                f'{data}, no valor de R$ {valor.replace(".", ",")}. '
                f'Protocolo: {protocolo}. Segue para disponibilização pelo canal autorizado.')
    if acao == 'pedir_informacao':
        return f'Olá! Para identificar o comprovante correto, poderia informar {motivo}? Obrigada!'
    return 'Olá! Sua solicitação precisa de análise do time financeiro. O time retornará com uma atualização.'


def _identidade(pedido, cadastros):
    """Na base ficticia, o identificador do export e conferido no cadastro.

    Em producao: a origem do CSV, cabecalhos EML ou JSON exportado NAO sao
    prova de autenticacao. Exigir token/SSO ou dados validados pelo conector.
    """
    canal = (pedido.get('canal') or '').upper()
    ident = (pedido.get('identificador_canal') or '').strip()
    tipo = (pedido.get('tipo_identificador') or '').upper()
    if canal == 'SLACK' and tipo == 'SLACK_ID_EXPORTADO':
        return identificar_area_solicitante(cadastros, slack_id=ident)
    if canal == 'EMAIL' and tipo == 'EMAIL_REMETENTE_EXPORTADO':
        return identificar_area_solicitante(cadastros, email=ident)
    if canal == 'CSV' and tipo == 'EMAIL_DECLARADO_CSV':
        return identificar_area_solicitante(cadastros, email=ident)
    return '', 'CANAL_SEM_IDENTIFICACAO_CONFIAVEL'


def _permissao(pedido, reg, cadastros):
    """Vincula identidade do canal ao cadastro e valida regra do CC e folha."""
    canal = (pedido.get('canal') or '').upper()
    ident = (pedido.get('identificador_canal') or '').strip()
    tipo = (pedido.get('tipo_identificador') or '').upper()
    if canal == 'SLACK' and tipo == 'SLACK_ID_EXPORTADO':
        return verificar_permissao(reg, cadastros, slack_id_autenticado=ident)
    if canal in {'EMAIL', 'CSV'} and tipo in {'EMAIL_REMETENTE_EXPORTADO', 'EMAIL_DECLARADO_CSV'}:
        return verificar_permissao(reg, cadastros, email_autenticado=ident)
    return 'BLOQUEADO', 'IDENTIDADE_NAO_VERIFICADA'


def _escolher_via(pagamento):
    """Prefere a segunda via mais recente; desempate estavel por arquivo e ID.

    Nao corrige, deduz ou gera valores. Conflitos financeiros sao barrados antes.
    """
    def chave(r):
        via = str(r.get('via_norm') or r.get('via') or '').strip()
        emitido = (r.get('emitido_em_norm') or '').strip()
        return (2 if via == '2' else 1, emitido, (r.get('arquivo_origem') or '').strip(),
                (r.get('id_registro') or '').strip())
    return max(pagamento.registros, key=chave)


def _dados_faltantes(pedido):
    faltam = []
    if not pedido.get('data_pagamento_pedida') and not pedido.get('mes_referencia'):
        faltam.append('a data')
    if not pedido.get('valor_pedido') or pedido.get('status_valor') != 'EXATO':
        faltam.append('o valor exato')
    if not pedido.get('fornecedor_candidato') and not pedido.get('protocolo_pedido'):
        faltam.append('o fornecedor ou protocolo')
    if not faltam:
        return 'o protocolo do pagamento ou outro dado para diferenciá-lo'
    return ' e '.join(faltam[:2])


def decidir(pedido, pagamentos, indice, cadastros):
    """Executa as seis regras de negocio. NUNCA faz envio real."""
    busca = buscar_pedido(pedido, pagamentos, indice)
    encontrados = busca['pagamentos']

    # Se a pessoa nao for cadastrada, nao revelar existencia nem atributos
    # dos comprovantes, inclusive em pedidos ambiguos.
    area, identificacao = _identidade(pedido, cadastros)
    if identificacao != 'OK':
        motivo = 'Identidade não confirmada no cadastro; encaminhar ao financeiro.'
        return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))

    status = busca['status_busca']
    if status in {'PISTAS_INSUFICIENTES', 'PISTA_DATA_INSEGURA'}:
        falta = _dados_faltantes(pedido)
        return _linha(pedido, 'pedir_informacao', f'Dados insuficientes ou data insegura: {falta}.',
                      _resposta('pedir_informacao', falta))

    if not encontrados:
        motivo = 'Nenhum comprovante correspondente às informações exatas fornecidas.'
        return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))

    # Pedido explicitamente de folha: nao permite selecionar outros CCs.
    if pedido.get('tipo_solicitacao') == 'FOLHA':
        if area not in {'RH', 'FINANCAS'}:
            motivo = 'Solicitação de folha restrita a RH e Finanças.'
            return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))
        encontrados = [p for p in encontrados if p.valores.get('cc_efetivo') == CC_FOLHA]
        if not encontrados:
            motivo = 'Nenhum comprovante de folha correspondente às informações apresentadas.'
            return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))

    if len(encontrados) > 1:
        falta = _dados_faltantes(pedido)
        return _linha(pedido, 'pedir_informacao',
                      f'Mais de um pagamento possível; solicitar {falta}.',
                      _resposta('pedir_informacao', falta))

    pagamento = encontrados[0]
    if pagamento.inconsistente:
        motivo = 'Mesmo protocolo com dados financeiros conflitantes; revisão humana obrigatória.'
        return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))
    if pagamento.bloqueado:
        motivo = 'Pagamento bloqueado por inconsistência cadastral ou de qualidade.'
        return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))

    # Garantia de informacao minima: nao basta que a busca retorne um
    # unico resultado, se o pedido mencionou apenas mes ou fornecedor.
    # Folha e um identificador de tipo unico e pode ter mes + valor exato.
    if not pedido.get('protocolo_pedido'):
        data_exata = bool(pedido.get('data_pagamento_pedida'))
        valor_exato = bool(pedido.get('valor_pedido')) and pedido.get('status_valor') == 'EXATO'
        tem_fornecedor = bool(pedido.get('fornecedor_candidato'))
        minimo = ((data_exata or valor_exato) and tem_fornecedor) or (data_exata and valor_exato)
        if pedido.get('tipo_solicitacao') == 'FOLHA':
            minimo = (data_exata or valor_exato)
        if not minimo:
            falta = _dados_faltantes(pedido)
            return _linha(pedido, 'pedir_informacao', 'Pedido sem informações precisas suficientes para envio.',
                          _resposta('pedir_informacao', falta))

    escolhido = _escolher_via(pagamento)
    permissao, justificativa_permissao = _permissao(pedido, escolhido, cadastros)
    if permissao != 'AUTORIZADO_POR_POLITICA':
        motivo = f'Solicitante sem permissão confirmada: {justificativa_permissao}.'
        return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))

    # Estimativas monetarias NAO sao utilizadas como filtro de igualdade na busca.
    # Sao somente um sinal de coerencia, apos a escolha de candidato unico e
    # a autorizacao por politica. Divergencias relevantes exigem confirmacao.
    if pedido.get('valor_pedido') and str(pedido.get('status_valor', '')).startswith('APROXIMADO'):
        evidencia_forte = bool(pedido.get('protocolo_pedido')) or (
            pedido.get('status_fornecedor') == 'EXATO_CADASTRO'
            and pedido.get('status_data') in {'EXATA', 'RELATIVA_ONTEM'}
        )
        try:
            estimativa = Decimal(str(pedido['valor_pedido']))
            valor_registrado = Decimal(str(pagamento.valores.get('valor_norm', '')))
            coerente = (estimativa > 0 and valor_registrado > 0
                        and abs(valor_registrado - estimativa) <= estimativa * Decimal('0.05'))
        except (InvalidOperation, ValueError, TypeError):
            coerente = False
        if not (evidencia_forte and coerente):
            motivo = ('O valor informado é aproximado e não há evidências suficientes de '
                      'correspondência; confirmar o valor exato antes de disponibilizar o comprovante.')
            return _linha(pedido, 'pedir_informacao', motivo,
                          _resposta('pedir_informacao', 'o valor exato do pagamento'))

    protocolo = pagamento.valores.get('protocolo_norm') or ''
    arquivo = escolhido.get('arquivo_origem') or ''
    if not protocolo or not arquivo or not pagamento.valores.get('data_norm') or not pagamento.valores.get('valor_norm'):
        motivo = 'Campos essenciais do comprovante ausentes; revisão humana.'
        return _linha(pedido, 'escalar', motivo, _resposta('escalar', motivo))

    motivo = ('Pagamento único; permissão confirmada; segunda via selecionada.'
              if len(pagamento.registros) > 1 and (escolhido.get('via_norm') or '') == '2'
              else 'Pagamento único; permissão confirmada pela política.')
    return _linha(pedido, 'enviar', motivo, _resposta('enviar', motivo, pagamento, escolhido),
                  protocolo=protocolo, arquivo=arquivo)


def _linha(pedido, acao, justificativa, resposta, protocolo='', arquivo=''):
    assert acao in {'enviar', 'pedir_informacao', 'escalar'}
    if acao != 'enviar':
        protocolo = arquivo = ''  # nenhuma revelacao de documento nao autorizado
    return {'id_pedido': pedido['id_pedido'], 'acao': acao, 'protocolo': protocolo,
            'arquivo': arquivo, 'justificativa': justificativa, 'resposta_rascunho': resposta}


def executar():
    for entrada in (PAGAMENTOS, PEDIDOS):
        if not entrada.is_file():
            raise FileNotFoundError(f'Arquivo não encontrado: {entrada}')
    cadastros = carregar_cadastros()
    with PAGAMENTOS.open(encoding='utf-8-sig', newline='') as f:
        pagamentos = consolidar_pagamentos(csv.DictReader(f))
    indice = construir_indice(pagamentos)
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    contagem = Counter()
    total = 0
    with PEDIDOS.open(encoding='utf-8-sig', newline='') as entrada, \
         SAIDA.open('w', encoding='utf-8-sig', newline='') as saida:
        writer = csv.DictWriter(saida, fieldnames=CAMPOS)
        writer.writeheader()
        for pedido in csv.DictReader(entrada):
            decisao = decidir(pedido, pagamentos, indice, cadastros)
            writer.writerow(decisao)
            contagem[decisao['acao']] += 1
            total += 1
    resumo = {'etapa': 'decisao_preliminar_sem_envio_real',
              'total': total, 'acoes': dict(contagem),
              'avisos': ['Identidade simulada dos exports deve ser autenticada em produção.',
                         'Nao houve transferencia de arquivos.',
                         'Resultado ainda nao comparado ao gabarito de 200 pedidos.',
                         'Nenhum LLM foi empregado nesta etapa.']}
    RELATORIO.write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding='utf-8')
    print('DECISOES PRELIMINARES (SEM ENVIO)')
    print('Pedidos:', total, '| Acoes:', dict(contagem))
    print('Saida privada:', SAIDA)
    print('Diagnostico agregado:', RELATORIO)
    return resumo


if __name__ == '__main__':
    executar()
