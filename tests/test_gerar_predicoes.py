"""Testes da exportacao do CSV exigido."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from gerar_predicoes import preparar_predicoes


def decisao(identificador='PED-0001', acao='enviar', **extras):
    registro = {
        'id_pedido': identificador,
        'acao': acao,
        'protocolo': 'PAG-2026-000001' if acao == 'enviar' else '',
        'arquivo': 'comprovante.xml' if acao == 'enviar' else '',
        'justificativa': 'Pagamento localizado e autorizado.' if acao == 'enviar' else 'Dados insuficientes.',
        'resposta_rascunho': 'Olá! Segue confirmação do protocolo PAG-2026-000001.' if acao == 'enviar' else 'Olá! Poderia informar a data?',
    }
    registro.update(extras)
    return registro


class TestarGeracaoPredicoes(unittest.TestCase):
    def gerar(self, decisoes, treino):
        return preparar_predicoes(decisoes, treino, total_esperado=len(decisoes) - len(treino))

    def test_exclui_apenas_ids_treino(self):
        linhas = self.gerar([decisao('PED-0001'), decisao('PED-0002', 'escalar')], {'PED-0001'})
        self.assertEqual([l['Id_pedido'] for l in linhas], ['PED-0002'])

    def test_preserva_cabecalhos_requeridos(self):
        linha = self.gerar([decisao()], set())[0]
        self.assertEqual(list(linha), ['Id_pedido', 'acao', 'Protocolo', 'Arquivo', 'Justificativa', 'resposta_rascunho'])

    def test_nao_altera_acao_original(self):
        linha = self.gerar([decisao(acao='pedir_informacao')], set())[0]
        self.assertEqual(linha['acao'], 'pedir_informacao')

    def test_ordena_ids_numericamente(self):
        linhas = self.gerar([decisao('PED-0010'), decisao('PED-0002')], set())
        self.assertEqual([r['Id_pedido'] for r in linhas], ['PED-0002', 'PED-0010'])

    def test_nao_permite_id_duplicado(self):
        with self.assertRaises(ValueError):
            self.gerar([decisao(), decisao()], set())

    def test_envio_exige_arquivo(self):
        with self.assertRaises(ValueError):
            self.gerar([decisao(arquivo='')], set())

    def test_nao_envio_nao_expoe_documento(self):
        with self.assertRaises(ValueError):
            self.gerar([decisao(acao='escalar', protocolo='PAG-2026-000001')], set())

    def test_resposta_sem_dados_bancarios_numericos(self):
        with self.assertRaises(ValueError):
            self.gerar([decisao(resposta_rascunho='Conta 123456789012.')], set())

    def test_nao_inclui_rotulos_de_treino(self):
        with self.assertRaises(ValueError):
            self.gerar([decisao('PED-0001')], {'PED-0100'})

    def test_resposta_ate_cinco_linhas(self):
        with self.assertRaises(ValueError):
            self.gerar([decisao(resposta_rascunho='\n'.join('abc' for _ in range(6)))], set())


if __name__ == '__main__':
    unittest.main()
