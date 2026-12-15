r"""Etapa 4.5A: experimento de recuperacao aproximada de fornecedores.

Sem LLM, sem treino nos rotulos, sem alterar previsoes e SEM autorizar pagamentos.
Apenas propoe candidatos a revisar para pedidos sem fornecedor reconhecido.

Na raiz do projeto:
    .\.venv\Scripts\python.exe src\sugerir_fornecedores.py

Requer o arquivo private data/processed/pedidos_interpretados.csv e o cadastro
original de centros de custo. Saidas detalhadas permanecem em data/processed/.
"""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
import csv
import json
import re
import unicodedata

from cadastros_permissoes import carregar_cadastros

ROOT = Path(__file__).resolve().parent.parent
PEDIDOS = ROOT / 'data' / 'processed' / 'pedidos_interpretados.csv'
DIVERGENCIAS = ROOT / 'data' / 'processed' / 'divergencias_treino_privado.csv'
SAIDA_PRIVADA = ROOT / 'data' / 'processed' / 'sugestoes_fornecedores.csv'
RELATORIO = ROOT / 'results' / 'diagnostico_sugestoes_fornecedores.json'

MESES = ('JANEIRO', 'FEVEREIRO', 'MARCO', 'ABRIL', 'MAIO', 'JUNHO',
         'JULHO', 'AGOSTO', 'SETEMBRO', 'OUTUBRO', 'NOVEMBRO', 'DEZEMBRO')

# A sintaxe e deliberadamente restrita: se nao entender, nao propoe fornecedor.
ABERTURA = re.compile(
    r'\b(?:COMPROVANTE\s+DO\s+PAGAMENTO\s+PARA\s+(?:A|O)|'
    r'COMPROVANTE\s+(?:DO\s+PAGAMENTO\s+)?(?:DA|DO)|'
    r'PAGAMENTO\s+PARA\s+(?:A|O)|PAGAMENTO\s+(?:DA|DO))\s+', re.I)
FIM = re.compile(
    rf'\s+PAGA?\s+EM\b|\s+DE\s+(?:\d{{1,4}}\b|{"|".join(MESES)}\b)|'
    r',\s*(?:DE|UNS?|CERCA|NO\s+VALOR)\b|\?|!|$', re.I)


def norm(texto):
    decompor = unicodedata.normalize('NFKD', str(texto or '').upper())
    sem_acento = ''.join(c for c in decompor if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', re.sub(r'[^A-Z0-9&]+', ' ', sem_acento)).strip()


def extrair_mencao(texto):
    """Captura SOMENTE a entidade mencionada em padroes de pedidos conhecidos.

    Nao usa nome/area declarada pelo remetente como prova de autenticidade.
    """
    texto_sem_acento = unicodedata.normalize('NFKD', str(texto or ''))
    texto_sem_acento = ''.join(c for c in texto_sem_acento if not unicodedata.combining(c))
    m = ABERTURA.search(texto_sem_acento)
    if not m:
        return ''
    restante = texto_sem_acento[m.end():]
    f = FIM.search(restante)
    trecho = restante[:f.start()] if f else restante
    trecho = norm(trecho)
    if not trecho or trecho in {'FOLHA', 'FOLHA DE PAGAMENTO'}:
        return ''
    # Mencoes grandes provavelmente nao foram segmentadas com seguranca.
    if len(trecho) > 90 or len(trecho) < 4:
        return ''
    return trecho


def trigramas(texto):
    s = '  ' + texto + '  '
    return {s[i:i+3] for i in range(len(s)-2)}


class CatalogoAproximado:
    """Busca por n-gramas; compara apenas a shortlist com SequenceMatcher."""
    def __init__(self, nomes):
        self.nomes = sorted({norm(n) for n in nomes if norm(n)})
        self.grupos = {n: trigramas(n) for n in self.nomes}
        self.invertido = defaultdict(set)
        for nome, grupos in self.grupos.items():
            for grama in grupos:
                self.invertido[grama].add(nome)

    def sugerir(self, mencao):
        if not mencao:
            return []
        gramas = trigramas(norm(mencao))
        sobreposicao = Counter()
        for g in gramas:
            sobreposicao.update(self.invertido.get(g, ()))
        # Pega os 45 fornecedores mais proximos em trigramas para comparacao exata.
        preselecionados = sorted(sobreposicao, key=lambda n: (
            -sobreposicao[n] / max(len(gramas | self.grupos[n]), 1), n))[:45]
        resultados = []
        for nome in preselecionados:
            seq = SequenceMatcher(None, norm(mencao), nome).ratio()
            jaccard = len(gramas & self.grupos[nome]) / len(gramas | self.grupos[nome])
            # Dois sinais complementares; score nao e probabilidade.
            score = 0.75 * seq + 0.25 * jaccard
            resultados.append((nome, round(score, 4)))
        resultados.sort(key=lambda t: (-t[1], t[0]))
        return resultados[:3]


def classificar(resultados):
    if not resultados:
        return 'SEM_SUGESTAO'
    primeiro = resultados[0][1]
    segundo = resultados[1][1] if len(resultados) > 1 else 0
    if primeiro >= 0.80 and primeiro - segundo >= 0.075:
        return 'SUGESTAO_FORTE_PARA_CONFERIR'
    if primeiro >= 0.68:
        return 'SUGESTAO_AMBIGUA'
    return 'SEM_CORRESPONDENCIA_CONFIAVEL'


def _ler_csv(caminho):
    with caminho.open(encoding='utf-8-sig', newline='') as arquivo:
        yield from csv.DictReader(arquivo)


def executar():
    if not PEDIDOS.is_file():
        raise FileNotFoundError('Execute primeiro src/interpretar_pedidos.py')
    cadastro = carregar_cadastros()
    catalogo = CatalogoAproximado(cadastro['fornecedor_nome'].keys())
    SAIDA_PRIVADA.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.parent.mkdir(parents=True, exist_ok=True)

    saida_campos = ['id_pedido', 'mencao_fornecedor', 'sugestao_1', 'score_1',
                    'sugestao_2', 'score_2', 'status_sugestao']
    contagem = Counter()
    privados = {}
    pedidos_analisados = 0
    with SAIDA_PRIVADA.open('w', encoding='utf-8-sig', newline='') as saida:
        writer = csv.DictWriter(saida, fieldnames=saida_campos)
        writer.writeheader()
        for pedido in _ler_csv(PEDIDOS):
            if (pedido.get('tipo_solicitacao') == 'FOLHA' or
                    pedido.get('status_fornecedor') != 'NAO_RECONHECIDO'):
                continue
            texto = ' '.join((pedido.get('assunto') or '', pedido.get('texto') or ''))
            mencao = extrair_mencao(texto)
            candidatos = catalogo.sugerir(mencao)
            status = classificar(candidatos)
            registro = {
                'id_pedido': pedido['id_pedido'], 'mencao_fornecedor': mencao,
                'sugestao_1': candidatos[0][0] if candidatos else '',
                'score_1': candidatos[0][1] if candidatos else '',
                'sugestao_2': candidatos[1][0] if len(candidatos) > 1 else '',
                'score_2': candidatos[1][1] if len(candidatos) > 1 else '',
                'status_sugestao': status,
            }
            writer.writerow(registro)
            contagem[status] += 1
            pedidos_analisados += 1
            privados[pedido['id_pedido']] = status

    auditoria = {}
    if DIVERGENCIAS.exists():
        treino = Counter()
        for erro in _ler_csv(DIVERGENCIAS):
            if erro['id_pedido'] in privados:
                treino[(erro['hipotese_causa'], privados[erro['id_pedido']])] += 1
        auditoria = {f'{causa}|{status}': n for (causa, status), n in sorted(treino.items())}

    diagnostico = {
        'etapa': 'experimento_de_similaridade_textual_sem_autorizacao',
        'pedidos_analisados': pedidos_analisados,
        'status_sugestao': dict(contagem),
        'distribuicao_nas_divergencias_do_treino': auditoria,
        'alertas': [
            'Scores sao heuristicas de similaridade, NAO probabilidades nem validacao de identidade.',
            'Esta etapa NAO usa LLM nem altera as acoes, protocolos ou arquivos escolhidos.',
            'Sugestoes nao podem autorizar envio; requerem validacao de pagamento e politica.',
            'Nomes e IDs individuais permanecem somente em data/processed/.',
            'Nao otimizar limiares e medir desempenho final nos mesmos 200 rotulos.',
        ],
    }
    RELATORIO.write_text(json.dumps(diagnostico, ensure_ascii=False, indent=2), encoding='utf-8')
    print('EXPERIMENTO DE SIMILARIDADE TEXTUAL')
    print('Pedidos analisados:', pedidos_analisados)
    print('Situacoes:', dict(contagem))
    if auditoria:
        print('Distribuicao agregada nas divergencias:', auditoria)
    print('Sugestoes PRIVADAS:', SAIDA_PRIVADA)
    print('Diagnostico agregado:', RELATORIO)
    print('ATENCAO: nenhuma decisao de envio foi alterada.')
    return diagnostico


if __name__ == '__main__':
    executar()
