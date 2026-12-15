"""Testes offline para src/ia_semantica.py (NAO chamam API)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from ia_semantica_groq import (mascarar_dados_sensiveis, validar_extracao,
                          extrair_texto_resposta, chamar_modelo, DEMO)


def exemplo(**alteracoes):
    base = dict(tipo_solicitacao='COMPROVANTE', fornecedor_mencionado='Vaguarda Tecnologia',
                valor_mencionado='8,2 mil', data_mencionada='maio',
                protocolo_mencionado='', ambiguidade=True)
    base.update(alteracoes)
    return base


class TestIASemantica(unittest.TestCase):
    def test_extrai_pistas_literais(self):
        self.assertEqual(validar_extracao(exemplo(), DEMO[0][1])['valor_mencionado'], '8,2 mil')

    def test_nao_aceita_fornecedor_inventado(self):
        with self.assertRaises(ValueError):
            validar_extracao(exemplo(fornecedor_mencionado='Empresa Ficticia'), DEMO[0][1])

    def test_nao_aceita_data_inventada(self):
        with self.assertRaises(ValueError):
            validar_extracao(exemplo(data_mencionada='2026-05-01'), DEMO[0][1])

    def test_nao_aceita_valor_convertido(self):
        with self.assertRaises(ValueError):
            validar_extracao(exemplo(valor_mencionado='8200.00'), DEMO[0][1])

    def test_nao_tem_chave_de_autorizacao_no_schema(self):
        with self.assertRaises(ValueError):
            validar_extracao({**exemplo(), 'acao': 'enviar'}, DEMO[0][1])

    def test_folha_nao_pode_ser_inventada(self):
        with self.assertRaises(ValueError):
            validar_extracao(exemplo(tipo_solicitacao='FOLHA'), DEMO[0][1])

    def test_redacao_dados(self):
        text = 'email ana@empresa.com CPF 123.456.789-01 e conta 123456789012345'
        res = mascarar_dados_sensiveis(text)
        self.assertNotIn('ana@empresa.com', res)
        self.assertNotIn('123.456.789-01', res)
        self.assertNotIn('123456789012345', res)

    def test_output_extrai_json(self):
        import json
        mock = {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(exemplo())}}]}
        self.assertEqual(extrair_texto_resposta(mock), exemplo())

    def test_api_simulada_sem_rede(self):
        import json
        conteudo = {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(exemplo())}}],
            'usage': {'prompt_tokens': 100, 'completion_tokens': 50}}
        resposta = Mock()
        resposta.read.return_value = json.dumps(conteudo).encode()
        ctx = Mock()
        ctx.__enter__ = Mock(return_value=resposta)
        ctx.__exit__ = Mock(return_value=False)
        opener = Mock(return_value=ctx)
        dados, uso = chamar_modelo(DEMO[0][1], chave='CHAVE_FAKE', opener=opener)
        self.assertEqual(dados['fornecedor_mencionado'], 'Vaguarda Tecnologia')
        self.assertEqual(uso['input_tokens'], 100)
        chamada = opener.call_args.args[0]
        payload = json.loads(chamada.data)
        self.assertEqual(chamada.full_url, 'https://api.groq.com/openai/v1/chat/completions')
        self.assertEqual(payload['model'], 'openai/gpt-oss-20b')
        self.assertTrue(payload['response_format']['json_schema']['strict'])
        self.assertNotIn('acao', payload['response_format']['json_schema']['schema']['properties'])


if __name__ == '__main__':
    unittest.main()
