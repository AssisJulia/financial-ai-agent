"""Testes do experimento de matching aproximado, sem conferir permissoes."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from sugerir_fornecedores import CatalogoAproximado, classificar, extrair_mencao


class TestSugestaoFornecedores(unittest.TestCase):
    def setUp(self):
        self.catalogo = CatalogoAproximado([
            'VANGUARDA TECNOLOGIA LTDA',
            'HORIZONTE ENGENHARIA LTDA',
            'SERRANO TRANSPORTES EPP',
        ])

    def test_extrai_nome_com_erro_no_pedido(self):
        t = 'Preciso do comprovante do pagamento da Vaguarda Tecnologia Ltda, de 2026-08-24, uns R$ 0,9 mil.'
        self.assertEqual(extrair_mencao(t), 'VAGUARDA TECNOLOGIA LTDA')

    def test_extrai_fornecedor_mes_sem_valor(self):
        self.assertEqual(
            extrair_mencao('Podem enviar o comprovante do pagamento para a Órbita Sistemas? Foi em outubro.'),
            'ORBITA SISTEMAS',
        )

    def test_folha_nao_e_fornecedor(self):
        self.assertEqual(extrair_mencao('Preciso do comprovante da folha de pagamento de julho.'), '')

    def test_nao_inventa_fornecedor_sem_padrao(self):
        self.assertEqual(extrair_mencao('Tem aquele documento de ontem?'), '')

    def test_sugere_nome_proximo_mas_nao_autoriza(self):
        resultados = self.catalogo.sugerir('VAGUARDA TECNOLOGIA LTDA')
        self.assertEqual(resultados[0][0], 'VANGUARDA TECNOLOGIA LTDA')
        self.assertGreater(resultados[0][1], 0.8)

    def test_nome_aleatorio_sem_confianca(self):
        status = classificar(self.catalogo.sugerir('EMPRESA COMPLETAMENTE DIFERENTE'))
        self.assertNotEqual(status, 'SUGESTAO_FORTE_PARA_CONFERIR')

    def test_resultado_vazio(self):
        self.assertEqual(classificar([]), 'SEM_SUGESTAO')


if __name__ == '__main__':
    unittest.main()
