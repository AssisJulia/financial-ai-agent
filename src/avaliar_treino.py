"""Avalia as 200 respostas rotuladas sem treinar ou modificar previsoes.

As metricas do conjunto de treino NAO estimam, por si so, desempenho nos
7.800 pedidos ocultos. Nao publica IDs nem exemplos individualizados.
"""
from pathlib import Path
from collections import Counter
import csv
import json

ROOT = Path(__file__).resolve().parent.parent
GABARITO = ROOT / 'data' / 'input' / 'base_candidato' / 'treino' / 'respostas_treino.csv'
PREVISOES = ROOT / 'data' / 'processed' / 'decisoes_preliminares.csv'
RELATORIO = ROOT / 'results' / 'avaliacao_treino.json'


def executar():
    for p in (GABARITO, PREVISOES):
        if not p.is_file():
            raise FileNotFoundError(f'Arquivo nao encontrado: {p}')
    with GABARITO.open('r', encoding='utf-8-sig', newline='') as f:
        verdade = list(csv.DictReader(f))
    with PREVISOES.open('r', encoding='utf-8-sig', newline='') as f:
        previsoes = {r['id_pedido']: r for r in csv.DictReader(f)}
    matriz = Counter()
    acoes_corretas = correspondencias_completas = envios_errados = 0
    for v in verdade:
        p = previsoes.get(v['id_pedido'])
        if p is None:
            raise ValueError(f'Faltou resultado de {v["id_pedido"]}')
        matriz[(v['acao'], p['acao'])] += 1
        acao_certa = v['acao'] == p['acao']
        detalhamento_certo = (v['acao'] != 'enviar' or
                              (v['protocolo'] == p['protocolo'] and v['arquivo'] == p['arquivo']))
        acoes_corretas += int(acao_certa)
        correspondencias_completas += int(acao_certa and detalhamento_certo)
        envios_errados += int(p['acao'] == 'enviar' and v['acao'] != 'enviar')
    n = len(verdade)
    saida = {
        'amostra': '200 exemplos rotulados de treinamento; nao estima desempenho oculto',
        'avaliados': n,
        'acerto_acao': acoes_corretas,
        'taxa_acerto_acao': round(acoes_corretas / n, 4),
        'acerto_acao_protocolo_arquivo': correspondencias_completas,
        'envios_indicados_indevidamente_na_amostra': envios_errados,
        'matriz_verdade_para_previsto': {f'{a}->{b}': n for (a,b), n in sorted(matriz.items())},
    }
    RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.write_text(json.dumps(saida, indent=2, ensure_ascii=False), encoding='utf-8')
    print('AVALIACAO DOS 200 EXEMPLOS ROTULADOS')
    print('Acerto de acao:', acoes_corretas, '/', n)
    print('Acerto de acao + protocolo + arquivo:', correspondencias_completas, '/', n)
    print('Envios indevidos detectados na amostra:', envios_errados)
    print('Relatorio agregado:', RELATORIO)
    print('IMPORTANTE: resultado de TREINO, nao dos 7800 ocultos.')
    return saida

if __name__ == '__main__':
    executar()
