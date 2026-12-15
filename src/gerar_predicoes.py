"""Gera predicoes.csv para os 7.800 pedidos sem rotulo.

Esta etapa NAO altera as decisoes, NAO usa gabarito para preencher predicoes,
e NAO envia comprovantes. E uma exportacao validada da linha de base.

Entradas:
  data/processed/decisoes_preliminares.csv  (8.000 decisoes, ambiente privado)
  data/input/base_candidato/treino/respostas_treino.csv  (200 IDs para excluir)

Saidas:
  results/predicoes.csv  (7.800 linhas com cabecalhos exigidos)
  results/diagnostico_entrega.json  (metricas agregadas)
"""

from collections import Counter
from pathlib import Path
import csv
import json
import os
import re
import tempfile

ROOT = Path(__file__).resolve().parent.parent
DECISOES = ROOT / 'data' / 'processed' / 'decisoes_preliminares.csv'
GABARITO = ROOT / 'data' / 'input' / 'base_candidato' / 'treino' / 'respostas_treino.csv'
SAIDA = ROOT / 'results' / 'predicoes.csv'
DIAGNOSTICO = ROOT / 'results' / 'diagnostico_entrega.json'

# O case solicita maiusculas nestes nomes; nao alterar a grafia.
COLUNAS = ['Id_pedido', 'acao', 'Protocolo', 'Arquivo', 'Justificativa', 'resposta_rascunho']
ACOES = {'enviar', 'pedir_informacao', 'escalar'}
ID_PATTERN = re.compile(r'^PED-\d+$')


def _ler_csv(caminho, colunas_obrigatorias):
    if not caminho.is_file():
        raise FileNotFoundError(f'Arquivo obrigatorio nao encontrado: {caminho}')
    with caminho.open('r', encoding='utf-8-sig', newline='') as f:
        leitor = csv.DictReader(f)
        presentes = set(leitor.fieldnames or [])
        faltantes = set(colunas_obrigatorias) - presentes
        if faltantes:
            raise ValueError(f'{caminho.name}: colunas ausentes: {sorted(faltantes)}')
        return list(leitor)


def _sem_dados_bancarios(texto):
    """Barreira adicional; nao substitui a validacao de resposta por revisao."""
    t = texto.casefold()
    if 'código de barras' in t or 'codigo de barras' in t:
        raise ValueError('Resposta menciona codigo de barras; revisar manualmente.')
    # Numeros extensos em texto livre podem ser dados de conta, CNPJ ou barcode.
    # Nunca permitir que passem para resposta sem revisao, exceto protocolo
    # formatado PAG-2026-XXXXXX (que tem apenas grupos de ate seis digitos).
    if re.search(r'(?<!\d)\d{8,}(?!\d)', texto):
        raise ValueError('Resposta contem sequencia numerica extensa; revisar possiveis dados sensiveis.')


def preparar_predicoes(decisoes, ids_treino, total_esperado=7800):
    """Filtra apenas por ID do treino; NAO le acao, protocolo ou outros rotulos."""
    ids_treino = set(ids_treino)
    vistos = set()
    saida = []
    para_treino = 0
    for num_linha, decisao in enumerate(decisoes, start=2):
        identificador = (decisao.get('id_pedido') or '').strip()
        if not ID_PATTERN.fullmatch(identificador):
            raise ValueError(f'Linha {num_linha}: id_pedido invalido.')
        if identificador in vistos:
            raise ValueError(f'ID duplicado em decisoes_preliminares.csv: {identificador}')
        vistos.add(identificador)
        if identificador in ids_treino:
            para_treino += 1
            continue

        acao = (decisao.get('acao') or '').strip().lower()
        protocolo = (decisao.get('protocolo') or '').strip()
        arquivo = (decisao.get('arquivo') or '').strip()
        justificativa = (decisao.get('justificativa') or '').strip()
        resposta = (decisao.get('resposta_rascunho') or '').strip()
        if acao not in ACOES:
            raise ValueError(f'{identificador}: acao invalida: {acao!r}')
        if not justificativa or not resposta:
            raise ValueError(f'{identificador}: justificativa/resposta vazia.')
        if len(resposta.splitlines()) > 5:
            raise ValueError(f'{identificador}: resposta com mais de 5 linhas.')
        _sem_dados_bancarios(resposta)
        if acao == 'enviar':
            if not protocolo or not arquivo:
                raise ValueError(f'{identificador}: envio sem protocolo ou arquivo.')
        elif protocolo or arquivo:
            raise ValueError(f'{identificador}: acao {acao} nao pode expor protocolo/arquivo.')

        saida.append({
            'Id_pedido': identificador,
            'acao': acao,
            'Protocolo': protocolo,
            'Arquivo': arquivo,
            'Justificativa': justificativa,
            'resposta_rascunho': resposta,
        })
    if para_treino != len(ids_treino):
        raise ValueError(f'Gabarito referencia {len(ids_treino)} IDs, mas apenas {para_treino} foram encontrados nas decisoes.')
    if len(saida) != total_esperado:
        raise ValueError(f'Quantidade de predições incorreta: {len(saida)}; esperado {total_esperado}.')
    saida.sort(key=lambda r: int(r['Id_pedido'].split('-')[1]))
    return saida


def executar():
    treino = _ler_csv(GABARITO, {'id_pedido'})
    ids_treino = [(r.get('id_pedido') or '').strip() for r in treino]
    if len(ids_treino) != 200 or len(set(ids_treino)) != 200:
        raise ValueError('Esperados 200 IDs distintos no treino.')
    decisoes = _ler_csv(DECISOES, {'id_pedido', 'acao', 'protocolo', 'arquivo',
                                    'justificativa', 'resposta_rascunho'})
    if len(decisoes) != 8000:
        raise ValueError(f'Esperadas 8.000 decisoes, recebidas {len(decisoes)}.')
    predicoes = preparar_predicoes(decisoes, ids_treino)

    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    # Salva arquivo temporario e substitui apenas apos validacao integral.
    arquivo_temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8-sig', newline='',
                                         suffix='.csv', prefix='.predicoes_',
                                         dir=SAIDA.parent, delete=False) as f:
            arquivo_temp = Path(f.name)
            gravador = csv.DictWriter(f, fieldnames=COLUNAS)
            gravador.writeheader()
            gravador.writerows(predicoes)
        # Verificacao independente: colunas e linhas sao exatamente as exigidas.
        with arquivo_temp.open(encoding='utf-8-sig', newline='') as f:
            leitor = csv.DictReader(f)
            if leitor.fieldnames != COLUNAS:
                raise ValueError('Cabecalho final incorreto.')
            ids_exportados = [r['Id_pedido'] for r in leitor]
        if len(ids_exportados) != 7800 or set(ids_exportados) & set(ids_treino):
            raise ValueError('Falha na validacao final: IDs de treino ou contagem.')
        os.replace(arquivo_temp, SAIDA)
    finally:
        if arquivo_temp and arquivo_temp.exists():
            arquivo_temp.unlink()

    resumo = {
        'etapa': 'exportacao_da_linha_de_base_sem_envio_real',
        'pedidos_total': len(decisoes),
        'pedidos_treino_excluidos': len(ids_treino),
        'predicoes_exportadas': len(predicoes),
        'acoes': dict(Counter(r['acao'] for r in predicoes)),
        'cabecalho': COLUNAS,
        'verificacoes': {
            'ids_unicos': True,
            'nenhum_id_treino': True,
            'envio_com_protocolo_e_arquivo': True,
            'nao_envio_sem_protocolo_e_arquivo': True,
            'respostas_ate_5_linhas': True,
        },
        'observacoes': [
            'Linha de base: nenhuma melhoria de IA foi integrada.',
            'Gabarito foi utilizado APENAS para excluir 200 IDs.',
            'Nenhum comprovante foi enviado realmente.',
            'Nao publicar a base de treinamento nem os arquivos financeiros privados.',
        ],
    }
    DIAGNOSTICO.write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding='utf-8')
    print('GERACAO DE PREDICOES — LINHA DE BASE')
    print(f'Pedidos: {len(decisoes)} | treino excluido: {len(ids_treino)} | predições: {len(predicoes)}')
    print('Acoes:', resumo['acoes'])
    print('Arquivo para entrega:', SAIDA)
    print('Diagnostico:', DIAGNOSTICO)
    print('ATENCAO: versao-base; IA ainda nao integrada; nenhum envio real.')
    return resumo


if __name__ == '__main__':
    executar()
