"""Diagnostico privado de divergencias dos 200 exemplos.

Uso (na raiz do projeto):
    .\\.venv\\Scripts\\python.exe src\\analisar_divergencias_treino.py

Nao altera decisoes nem utiliza rotulos ocultos. Nao publica dados de pedidos.
A classificacao de causa e uma HIPOTESE que orienta revisao tecnica.
"""

from collections import Counter, defaultdict
from pathlib import Path
import csv
import json

ROOT = Path(__file__).resolve().parent.parent
TREINO = ROOT / 'data' / 'input' / 'base_candidato' / 'treino' / 'respostas_treino.csv'
DECISOES = ROOT / 'data' / 'processed' / 'decisoes_preliminares.csv'
PEDIDOS = ROOT / 'data' / 'processed' / 'pedidos_interpretados.csv'
COMPROVANTES = ROOT / 'data' / 'processed' / 'comprovantes_com_cadastro.csv'
SAIDA_PRIVADA = ROOT / 'data' / 'processed' / 'divergencias_treino_privado.csv'
SAIDA_AGREGADA = ROOT / 'results' / 'diagnostico_divergencias_treino.json'


def ler_linhas(caminho):
    if not caminho.exists():
        raise FileNotFoundError(f'Arquivo nao encontrado: {caminho}')
    with caminho.open('r', encoding='utf-8-sig', newline='') as arquivo:
        yield from csv.DictReader(arquivo)


def diferente(esperado, previsto):
    if esperado['acao'] != previsto['acao']:
        return True
    if esperado['acao'] == 'enviar':
        return any(esperado[c] != previsto[c] for c in ('protocolo', 'arquivo'))
    return False


def hipotese(esperado, previsto, pedido, divergencia_vias=False):
    """Hipoteses para investigacao, nunca geram acao de atendimento."""
    if esperado['acao'] == 'enviar' and previsto['acao'] == 'escalar' and divergencia_vias:
        return 'POSSIVEL_DIVERGENCIA_FORNECEDOR_ENTRE_VIAS'

    sem_fornecedor = pedido.get('status_fornecedor') == 'NAO_RECONHECIDO'
    valor_aproximado = pedido.get('status_valor', '').startswith('APROXIMADO')
    data_exata = pedido.get('status_data') in {'EXATA', 'RELATIVA_ONTEM'}
    mes_apenas = pedido.get('status_data') in {'MES_APENAS', 'MES_ANO_APENAS'}
    sem_valor = pedido.get('status_valor') == 'AUSENTE'
    if sem_fornecedor and valor_aproximado and data_exata:
        return 'FORNECEDOR_NAO_RECONHECIDO_COM_VALOR_APROXIMADO'
    if sem_fornecedor and mes_apenas and sem_valor:
        return 'FORNECEDOR_NAO_RECONHECIDO_COM_MES_ISOLADO'
    return 'OUTRO_INVESTIGAR'


def verificar_vias(protocolo, registros):
    """Detecta potencial erro de codificacao, sem assumir que as vias sao identicas."""
    linhas = registros.get(protocolo, [])
    if len(linhas) < 2:
        return False
    nomes = {r.get('fornecedor_norm', '').strip() for r in linhas if r.get('fornecedor_norm', '').strip()}
    if len(nomes) < 2:
        return False
    # Outros campos precisam coincidir. Se divergirem, e conflito financeiro real.
    for campo in ('data_norm', 'valor_norm', 'cnpj_norm', 'cc_efetivo'):
        valores = {r.get(campo, '').strip() for r in linhas if r.get(campo, '').strip()}
        if len(valores) > 1:
            return False
    return True


def executar():
    rotulos = list(ler_linhas(TREINO))
    previsoes = {r['id_pedido']: r for r in ler_linhas(DECISOES)}
    pedidos = {r['id_pedido']: r for r in ler_linhas(PEDIDOS)}

    erros = []
    matriz = Counter()
    for rotulo in rotulos:
        pid = rotulo['id_pedido']
        if pid not in previsoes or pid not in pedidos:
            raise ValueError(f'Pedido do treino sem previsao/interpretacao: {pid}')
        previsto = previsoes[pid]
        matriz[(rotulo['acao'], previsto['acao'])] += 1
        if diferente(rotulo, previsto):
            erros.append((rotulo, previsto, pedidos[pid]))

    # Consulta SOMENTE os protocolos rotulados dos casos divergentes.
    protocolos = {r['protocolo'] for r, _, _ in erros if r['protocolo']}
    comprovantes = defaultdict(list)
    if protocolos and COMPROVANTES.exists():
        for linha in ler_linhas(COMPROVANTES):
            prot = linha.get('protocolo_norm', '').strip()
            if prot in protocolos:
                comprovantes[prot].append(linha)

    registros_privados = []
    causas = Counter()
    for esperado, previsto, pedido in erros:
        vias_divergentes = verificar_vias(esperado.get('protocolo', ''), comprovantes)
        causa = hipotese(esperado, previsto, pedido, vias_divergentes)
        causas[causa] += 1
        registros_privados.append({
            'id_pedido': esperado['id_pedido'],
            'acao_esperada': esperado['acao'],
            'acao_prevista': previsto['acao'],
            'protocolo_esperado': esperado.get('protocolo', ''),
            'arquivo_esperado': esperado.get('arquivo', ''),
            'protocolo_previsto': previsto.get('protocolo', ''),
            'arquivo_previsto': previsto.get('arquivo', ''),
            'status_fornecedor': pedido.get('status_fornecedor', ''),
            'status_data': pedido.get('status_data', ''),
            'status_valor': pedido.get('status_valor', ''),
            'hipotese_causa': causa,
            'justificativa_prevista': previsto.get('justificativa', ''),
        })

    SAIDA_PRIVADA.parent.mkdir(parents=True, exist_ok=True)
    with SAIDA_PRIVADA.open('w', encoding='utf-8-sig', newline='') as arquivo:
        campos = [
            'id_pedido', 'acao_esperada', 'acao_prevista', 'protocolo_esperado',
            'arquivo_esperado', 'protocolo_previsto', 'arquivo_previsto',
            'status_fornecedor', 'status_data', 'status_valor',
            'hipotese_causa', 'justificativa_prevista',
        ]
        writer = csv.DictWriter(arquivo, fieldnames=campos)
        writer.writeheader()
        writer.writerows(registros_privados)

    agregado = {
        'etapa': 'diagnostico_erros_em_200_rotulos_treino',
        'total_treino': len(rotulos),
        'acertos_completos': len(rotulos) - len(erros),
        'divergencias': len(erros),
        'matriz_confusao_verdade_para_previsto': {
            f'{real}->{previsto}': n for (real, previsto), n in sorted(matriz.items())
        },
        'hipoteses_de_causa': dict(sorted(causas.items())),
        'envios_falsos_no_treino': sum(
            n for (real, previsto), n in matriz.items()
            if previsto == 'enviar' and real != 'enviar'
        ),
        'observacoes': [
            'Causas sao hipoteses e devem ser confirmadas antes de alterar as regras.',
            'Rotulos de treino nao podem ser tratados como estimativa dos 7800 ocultos.',
            'O CSV detalhado e privado e nao deve ir para GitHub.',
            'Nao foi realizado nenhum envio, nem alterada qualquer previsao.',
        ],
    }
    SAIDA_AGREGADA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA_AGREGADA.write_text(json.dumps(agregado, indent=2, ensure_ascii=False), encoding='utf-8')

    print('DIAGNOSTICO DAS DIVERGENCIAS DO TREINO')
    print(f'Acertos completos: {agregado["acertos_completos"]}/{len(rotulos)}')
    print('Divergencias:', len(erros))
    print('Matriz:', agregado['matriz_confusao_verdade_para_previsto'])
    print('Hipoteses de causa:', agregado['hipoteses_de_causa'])
    print('Envios falsos no treino:', agregado['envios_falsos_no_treino'])
    print('Relatorio agregado:', SAIDA_AGREGADA)
    print('Detalhes PRIVADOS (nao publicar):', SAIDA_PRIVADA)
    return agregado


if __name__ == '__main__':
    executar()
