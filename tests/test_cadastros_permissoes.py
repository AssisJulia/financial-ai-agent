"""Testes locais: python -m unittest discover -s tests -p 'test_cadastros_permissoes.py' -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from cadastros_permissoes import resolver_centro_custo, verificar_permissao


CAD = {
    'centros': {'CC-MKT-01': 'MARKETING', 'CC-TEC-01': 'TECH', 'CC-RH-02': 'RH'},
    'fornecedor_cnpj': {'99100200000100': {'CC-MKT-01'}},
    'fornecedor_nome': {'AGENCIA EXEMPLO LTDA': {'CC-MKT-01'}},
    'emails': {
        'marketing@empresa.example': 'MARKETING',
        'tech@empresa.example': 'TECH',
        'rh@empresa.example': 'RH',
        'financas@empresa.example': 'FINANCAS',
    },
    'slack_ids': {'UMKT': 'MARKETING', 'UTEC': 'TECH'},
}


class TestCadastrosPermissoes(unittest.TestCase):
    def test_area_dona_autorizada(self):
        pgto = {'centro_custo_norm': 'CC-MKT-01', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual('AUTORIZADO_POR_POLITICA', verificar_permissao(pgto, CAD, email_autenticado='marketing@empresa.example')[0])

    def test_area_diferente_negada(self):
        pgto = {'centro_custo_norm': 'CC-MKT-01', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual(('NEGADO', 'AREA_NAO_DONA_DO_CC'), verificar_permissao(pgto, CAD, email_autenticado='tech@empresa.example'))

    def test_folha_rh_autorizada(self):
        p = {'centro_custo_norm': 'CC-RH-02', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual('AUTORIZADO_POR_POLITICA', verificar_permissao(p, CAD, email_autenticado='rh@empresa.example')[0])

    def test_folha_financas_autorizada(self):
        p = {'centro_custo_norm': 'CC-RH-02', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual('AUTORIZADO_POR_POLITICA', verificar_permissao(p, CAD, email_autenticado='financas@empresa.example')[0])

    def test_folha_outra_area_negada(self):
        p = {'centro_custo_norm': 'CC-RH-02', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual(('NEGADO', 'FOLHA_RESTRITA_RH_FINANCAS'), verificar_permissao(p, CAD, email_autenticado='marketing@empresa.example'))

    def test_cc_ausente_resolve_por_cnpj(self):
        p = {'cnpj_norm': '99.100.200/0001-00', 'centro_custo_norm': ''}
        self.assertEqual(('CC-MKT-01', 'MARKETING', 'FORNECEDOR_CNPJ', 'OK'), resolver_centro_custo(p, CAD))

    def test_cc_ausente_resolve_por_nome_exato(self):
        p = {'cnpj_norm': '', 'fornecedor_norm': 'Agência Exemplo Ltda', 'centro_custo_norm': ''}
        self.assertEqual(('CC-MKT-01', 'MARKETING', 'FORNECEDOR_NOME_EXATO', 'OK'), resolver_centro_custo(p, CAD))

    def test_cc_desconhecido_nao_substitui_pelo_fornecedor(self):
        p = {'cnpj_norm': '99100200000100', 'centro_custo_norm': 'CC-INEXISTENTE'}
        self.assertEqual('CENTRO_CUSTO_DESCONHECIDO', resolver_centro_custo(p, CAD)[3])

    def test_cnpj_desconhecido_nao_faz_fallback_por_nome(self):
        p = {'cnpj_norm': '99111222000100', 'fornecedor_norm': 'AGENCIA EXEMPLO LTDA', 'centro_custo_norm': ''}
        self.assertEqual('FORNECEDOR_CNPJ_NAO_LOCALIZADO', resolver_centro_custo(p, CAD)[3])

    def test_nao_cadastrado_bloqueia(self):
        p = {'centro_custo_norm': 'CC-MKT-01', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual('BLOQUEADO', verificar_permissao(p, CAD, email_autenticado='desconhecido@example.com')[0])

    def test_texto_sem_identidade_nao_autoriza(self):
        p = {'centro_custo_norm': 'CC-MKT-01', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual(('BLOQUEADO', 'IDENTIDADE_NAO_VERIFICADA'), verificar_permissao(p, CAD))

    def test_pagamento_revisar_bloqueia_mesmo_area_correta(self):
        p = {'centro_custo_norm': 'CC-MKT-01', 'situacao_qualidade': 'REVISAR'}
        self.assertEqual('BLOQUEADO', verificar_permissao(p, CAD, email_autenticado='marketing@empresa.example')[0])

    def test_duas_identidades_conflitantes_bloqueiam(self):
        p = {'centro_custo_norm': 'CC-MKT-01', 'situacao_qualidade': 'NORMALIZADO'}
        self.assertEqual(('BLOQUEADO', 'IDENTIDADES_CONFLITANTES'), verificar_permissao(p, CAD, email_autenticado='marketing@empresa.example', slack_id_autenticado='UTEC'))


if __name__ == '__main__':
    unittest.main()
