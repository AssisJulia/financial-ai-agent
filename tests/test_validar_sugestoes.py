"""Testes unitarios: propostas fuzzy NUNCA geram autorizacao ou envio."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from motor_busca import consolidar_pagamentos, construir_indice
from validar_sugestoes import validar_uma


def pag(prot, forn, data='2026-04-05', valor='120.00', status='APTO_VERIFICAR_PERMISSAO'):
    return {'id_registro': prot, 'protocolo_norm': prot,
            'fornecedor_norm': forn, 'data_norm': data, 'valor_norm': valor,
            'cc_efetivo': 'CC-TEST', 'situacao_qualidade': 'NORMALIZADO',
            'status_cadastro': status}


def pedido(**kwargs):
    return {'tipo_solicitacao': 'COMPROVANTE', 'fornecedor_candidato': '',
            'protocolo_pedido': '', 'data_pagamento_pedida': '', 'mes_referencia': '',
            'valor_pedido': '', 'status_valor': 'AUSENTE', 'status_data': 'AUSENTE', **kwargs}


def sugestao(**kwargs):
    return {'status_sugestao': 'SUGESTAO_FORTE_PARA_CONFERIR',
            'sugestao_1': 'FORNECEDOR A', 'score_1': '0.94',
            'sugestao_2': '', 'score_2': '', **kwargs}


class TestarValidacaoSugestoes(unittest.TestCase):
    def setUp(self):
        self.pagamentos = consolidar_pagamentos([pag('PAG-2026-000001', 'FORNECEDOR A')])
        self.indice = construir_indice(self.pagamentos)

    def validar(self, p=None, s=None):
        return validar_uma(p or pedido(mes_referencia='04'), s or sugestao(), self.pagamentos, self.indice)

    def test_sugestao_fraca_nao_e_testada_como_confirmacao(self):
        r = self.validar(s=sugestao(status_sugestao='SUGESTAO_AMBIGUA'))
        self.assertEqual(r['status_validacao'], 'SUGESTAO_NAO_FORTE')

    def test_folha_nao_participa_do_fuzzy(self):
        r = self.validar(p=pedido(tipo_solicitacao='FOLHA'))
        self.assertEqual(r['status_validacao'], 'NAO_APLICAVEL_FOLHA')

    def test_sugestao_com_mes_nao_pode_ser_confirmada(self):
        r = self.validar()
        self.assertEqual(r['status_validacao'], 'CANDIDATO_COM_EVIDENCIA_INSUFICIENTE')
        self.assertEqual(r['quantidade_candidatos'], 1)

    def test_data_e_valor_exatos_so_permite_revisao(self):
        r = self.validar(p=pedido(data_pagamento_pedida='2026-04-05', mes_referencia='04',
                                  valor_pedido='120.00', status_valor='EXATO', status_data='EXATA'))
        self.assertEqual(r['status_validacao'], 'CANDIDATO_COM_EVIDENCIAS_EXATAS_PARA_REVISAO')
        self.assertNotIn('enviar', str(r).lower())

    def test_sem_pagamento_nao_inventa(self):
        r = self.validar(p=pedido(data_pagamento_pedida='2026-04-09', mes_referencia='04', status_data='EXATA'))
        self.assertEqual(r['status_validacao'], 'SEM_PAGAMENTO_COMPATIVEL')

    def test_multiplos_pagamentos_nao_confirmam(self):
        pagamentos = consolidar_pagamentos([pag('PAG-2026-000001','FORNECEDOR A'),
                                             pag('PAG-2026-000002','FORNECEDOR A')])
        r = validar_uma(pedido(mes_referencia='04'), sugestao(), pagamentos, construir_indice(pagamentos))
        self.assertEqual(r['status_validacao'], 'MULTIPLOS_PAGAMENTOS')

    def test_registro_bloqueado_nao_e_promovido(self):
        pagamentos = consolidar_pagamentos([pag('PAG-2026-000001','FORNECEDOR A',status='BLOQUEADO_CADASTRO')])
        r = validar_uma(pedido(mes_referencia='04'), sugestao(), pagamentos, construir_indice(pagamentos))
        self.assertEqual(r['status_validacao'], 'PAGAMENTO_RESTRITO_OU_CONFLITANTE')

    def test_segundo_fornecedor_com_pagamento_gera_ambiguidade(self):
        pagamentos = consolidar_pagamentos([pag('PAG-2026-000001','FORNECEDOR A'),
                                             pag('PAG-2026-000002','FORNECEDOR B')])
        r = validar_uma(pedido(mes_referencia='04'), sugestao(sugestao_2='FORNECEDOR B',score_2='0.82'),
                        pagamentos, construir_indice(pagamentos))
        self.assertEqual(r['status_validacao'], 'AMBIGUIDADE_ENTRE_FORNECEDORES')


if __name__ == '__main__':
    unittest.main()
