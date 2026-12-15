"""Testes offline do fluxo IA -> busca -> políticas; só registros sintéticos."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from integrar_ia_demo import (
    DEMO, CADASTROS, SOLICITANTES_DEMO, REGISTROS_FAKE,
    construir_pedido, verificar_incerteza, decidir_com_trava,
)
from motor_busca import consolidar_pagamentos, construir_indice


class TestFluxoIADemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pagamentos = consolidar_pagamentos(REGISTROS_FAKE)
        cls.indice = construir_indice(cls.pagamentos)

    def pistas(self, caso):
        if caso == 1:
            return {'tipo_solicitacao':'COMPROVANTE','fornecedor_mencionado':'Vaguarda Tecnologia',
                    'valor_mencionado':'uns 8,2 mil','data_mencionada':'maio',
                    'protocolo_mencionado':'','ambiguidade':False}
        if caso == 2:
            return {'tipo_solicitacao':'FOLHA','fornecedor_mencionado':'',
                    'valor_mencionado':'','data_mencionada':'junho',
                    'protocolo_mencionado':'','ambiguidade':False}
        return {'tipo_solicitacao':'COMPROVANTE','fornecedor_mencionado':'',
                'valor_mencionado':'R$ 2.300,00','data_mencionada':'',
                'protocolo_mencionado':'PAG-2026-000123','ambiguidade':False}

    def simular(self, caso, identidade=None):
        ident, txt = DEMO[caso - 1]
        pedido, incerteza = construir_pedido(ident, txt, self.pistas(caso),
                                               identidade or SOLICITANTES_DEMO[ident])
        return decidir_com_trava(pedido, incerteza, self.pagamentos, self.indice, CADASTROS), incerteza

    def test_demo1_detecta_incerteza_que_llm_nao_sinalizou(self):
        d, flag = self.simular(1)
        self.assertTrue(flag)
        self.assertEqual(d['acao'], 'pedir_informacao')
        self.assertEqual(d['arquivo'], '')

    def test_demo2_mes_isolado_solicita_detalhes(self):
        d, flag = self.simular(2)
        self.assertTrue(flag)
        self.assertEqual(d['acao'], 'pedir_informacao')

    def test_demo3_protocolo_e_valor_com_politica_permitida(self):
        d, flag = self.simular(3)
        self.assertFalse(flag)
        self.assertEqual(d['acao'], 'enviar')
        self.assertEqual(d['protocolo'], 'PAG-2026-000123')

    def test_sem_permissao_nunca_envia(self):
        d, flag = self.simular(3, identidade='UOUTRO-DEMO')
        self.assertEqual(d['acao'], 'escalar')
        self.assertEqual(d['arquivo'], '')

    def test_modelo_nao_pode_inventar_protocolo(self):
        pistas = self.pistas(1)
        pistas['protocolo_mencionado'] = 'PAG-2026-000999'
        with self.assertRaises(ValueError):
            construir_pedido('DEMO-1', DEMO[0][1], pistas, 'UMKT-DEMO')

    def test_incerteza_nao_promove_envio(self):
        d, _ = self.simular(3)
        pedido, _ = construir_pedido('DEMO-3', DEMO[2][1], self.pistas(3), 'UMKT-DEMO')
        travado = decidir_com_trava(pedido, True, self.pagamentos, self.indice, CADASTROS)
        self.assertEqual(d['acao'], 'enviar')
        self.assertEqual(travado['acao'], 'pedir_informacao')
        self.assertFalse(travado['arquivo'])


if __name__ == '__main__':
    unittest.main()
