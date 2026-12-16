"""Testes do motor de decisao: foco na politica e no erro critico de acesso."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from motor_busca import consolidar_pagamentos, construir_indice
from decidir_atendimento import decidir


class TestDecisoes(unittest.TestCase):
    def setUp(self):
        self.cad = {
            'centros': {'CC-MKT-01': 'MARKETING', 'CC-TEC-01': 'TECH', 'CC-RH-02': 'RH'},
            'fornecedor_cnpj': {}, 'fornecedor_nome': {},
            'emails': {'ana@example.test': 'MARKETING', 'bia@example.test': 'RH',
                       'fabi@example.test': 'FINANCAS', 'leo@example.test': 'TECH'},
            'slack_ids': {'UANA': 'MARKETING', 'UBIA': 'RH'},
        }

    def reg(self, **extra):
        d = dict(id_registro='XML-1', protocolo_norm='PAG-2026-000001',
                 fornecedor_norm='FORNECEDOR TESTE', fornecedor='Fornecedor Teste',
                 data_norm='2026-05-13', valor_norm='1500.00',
                 centro_custo_norm='CC-MKT-01', cc_efetivo='CC-MKT-01',
                 area_dona_cc='MARKETING', situacao_qualidade='NORMALIZADO',
                 status_cadastro='APTO_VERIFICAR_PERMISSAO', via_norm='1',
                 arquivo_origem='comprovante.xml', emitido_em_norm='',
                 conta_final4='1234')
        d.update(extra)
        return d

    def req(self, **extra):
        d = dict(id_pedido='PED-001', canal='CSV',
                 tipo_identificador='EMAIL_DECLARADO_CSV',
                 identificador_canal='ana@example.test',
                 protocolo_pedido='', fornecedor_candidato='FORNECEDOR TESTE',
                 data_pagamento_pedida='2026-05-13', mes_referencia='05',
                 valor_pedido='1500.00', status_valor='EXATO', status_data='EXATA',
                 tipo_solicitacao='COMPROVANTE')
        d.update(extra)
        return d

    def run_decision(self, pedido=None, rows=None):
        ps = consolidar_pagamentos(rows if rows is not None else [self.reg()])
        ind = construir_indice(ps)
        return decidir(pedido or self.req(), ps, ind, self.cad)

    def test_area_dona_pode_enviar(self):
        r = self.run_decision()
        self.assertEqual(r['acao'], 'enviar')
        self.assertEqual(r['protocolo'], 'PAG-2026-000001')

    def test_protocolo_exato_com_valor_aproximado_pede_confirmacao(self):
        req = self.req(protocolo_pedido='PAG-2026-000001',
                       valor_pedido='9000.00', status_valor='APROXIMADO_MIL')
        resultado = self.run_decision(req)
        self.assertEqual(resultado['acao'], 'pedir_informacao')
        self.assertEqual(resultado['arquivo'], '')
        self.assertEqual(resultado['protocolo'], '')

    def test_data_fornecedor_e_valor_aproximado_nao_envia(self):
        req = self.req(protocolo_pedido='', valor_pedido='9000.00',
                       status_valor='APROXIMADO_MIL')
        resultado = self.run_decision(req)
        self.assertEqual(resultado['acao'], 'pedir_informacao')

    def test_valor_aproximado_compativel_com_data_fornecedor_exatos(self):
        req = self.req(valor_pedido='1450.00', status_valor='APROXIMADO_MIL',
                       status_fornecedor='EXATO_CADASTRO')
        self.assertEqual(self.run_decision(req)['acao'], 'enviar')

    def test_valor_aproximado_mesmo_valor_sem_evidencia_nao_envia(self):
        req = self.req(valor_pedido='1500.00', status_valor='APROXIMADO_MIL',
                       status_fornecedor='NAO_RECONHECIDO', protocolo_pedido='')
        self.assertEqual(self.run_decision(req)['acao'], 'pedir_informacao')

    def test_valor_aproximado_fora_tolerancia_pede_confirmacao(self):
        req = self.req(valor_pedido='1300.00', status_valor='APROXIMADO_MIL',
                       status_fornecedor='EXATO_CADASTRO')
        self.assertEqual(self.run_decision(req)['acao'], 'pedir_informacao')

    def test_valor_aproximado_coerente_sem_permissao_escalado(self):
        req = self.req(valor_pedido='1450.00', status_valor='APROXIMADO_MIL',
                       status_fornecedor='EXATO_CADASTRO',
                       identificador_canal='leo@example.test')
        self.assertEqual(self.run_decision(req)['acao'], 'escalar')

    def test_area_diferente_nunca_envia(self):
        r = self.run_decision(self.req(identificador_canal='leo@example.test'))
        self.assertEqual(r['acao'], 'escalar')
        self.assertEqual(r['arquivo'], '')

    def test_folha_rh_pode_enviar(self):
        row = self.reg(centro_custo_norm='CC-RH-02', cc_efetivo='CC-RH-02', area_dona_cc='RH')
        req = self.req(tipo_solicitacao='FOLHA', fornecedor_candidato='', identificador_canal='bia@example.test')
        self.assertEqual(self.run_decision(req,[row])['acao'], 'enviar')

    def test_folha_financas_pode_enviar(self):
        row = self.reg(centro_custo_norm='CC-RH-02', cc_efetivo='CC-RH-02', area_dona_cc='RH')
        req = self.req(tipo_solicitacao='FOLHA', fornecedor_candidato='', identificador_canal='fabi@example.test')
        self.assertEqual(self.run_decision(req,[row])['acao'], 'enviar')

    def test_folha_marketing_deve_escalar(self):
        row = self.reg(centro_custo_norm='CC-RH-02', cc_efetivo='CC-RH-02', area_dona_cc='RH')
        req = self.req(tipo_solicitacao='FOLHA', fornecedor_candidato='')
        self.assertEqual(self.run_decision(req,[row])['acao'], 'escalar')

    def test_multiplos_pagamentos_pede_info(self):
        a = self.reg(id_registro='R1', protocolo_norm='PAG-2026-000001')
        b = self.reg(id_registro='R2', protocolo_norm='PAG-2026-000002', data_norm='2026-05-14', valor_norm='3000.00')
        req = self.req(data_pagamento_pedida='', mes_referencia='05', valor_pedido='',status_valor='AUSENTE')
        self.assertEqual(self.run_decision(req,[a,b])['acao'], 'pedir_informacao')

    def test_mes_e_fornecedor_so_nao_autorizam_envio(self):
        req = self.req(data_pagamento_pedida='', mes_referencia='05', valor_pedido='',status_valor='AUSENTE')
        self.assertEqual(self.run_decision(req)['acao'], 'pedir_informacao')

    def test_sem_comprovante_escala(self):
        req = self.req(protocolo_pedido='PAG-2026-999999')
        self.assertEqual(self.run_decision(req)['acao'], 'escalar')

    def test_pedido_sem_pistas_pede_info(self):
        req = self.req(protocolo_pedido='', fornecedor_candidato='',
                       data_pagamento_pedida='', mes_referencia='',
                       valor_pedido='', status_valor='AUSENTE')
        self.assertEqual(self.run_decision(req)['acao'], 'pedir_informacao')

    def test_usuario_nao_cadastrado_escala(self):
        req = self.req(identificador_canal='desconhecido@example.test')
        self.assertEqual(self.run_decision(req)['acao'], 'escalar')

    def test_conflito_de_registros_escala(self):
        a = self.reg(id_registro='R1')
        b = self.reg(id_registro='R2', valor_norm='1600.00')
        self.assertEqual(self.run_decision(rows=[a,b])['acao'], 'escalar')

    def test_revisar_qualidade_nunca_envia(self):
        r = self.run_decision(rows=[self.reg(situacao_qualidade='REVISAR', status_cadastro='BLOQUEADO_QUALIDADE')])
        self.assertEqual(r['acao'], 'escalar')

    def test_usa_segunda_via(self):
        a = self.reg(id_registro='R1', via_norm='1', arquivo_origem='primeira.xml')
        b = self.reg(id_registro='R2', via_norm='2', arquivo_origem='segunda.xml',emitido_em_norm='2026-06-01')
        r = self.run_decision(rows=[a,b])
        self.assertEqual(r['acao'], 'enviar')
        self.assertEqual(r['arquivo'], 'segunda.xml')

    def test_dados_bancarios_nao_aparecem_na_resposta(self):
        r = self.run_decision(rows=[self.reg(conta_final4='9876', conta_destino='0001-1234567890')])
        self.assertEqual(r['acao'], 'enviar')
        self.assertNotIn('1234567890', r['resposta_rascunho'])
        self.assertNotIn('9876', r['resposta_rascunho'])

    def test_slack_id_e_nao_nome(self):
        req = self.req(canal='SLACK', tipo_identificador='SLACK_ID_EXPORTADO',
                       identificador_canal='UANA')
        self.assertEqual(self.run_decision(req)['acao'], 'enviar')

    def test_tipo_canal_desconhecido_escala(self):
        req = self.req(canal='CHAT',tipo_identificador='NOME',identificador_canal='Ana')
        self.assertEqual(self.run_decision(req)['acao'], 'escalar')

    def test_data_insegura_pede_info(self):
        req = self.req(status_data='INVALIDA')
        self.assertEqual(self.run_decision(req)['acao'], 'pedir_informacao')


if __name__ == '__main__':
    unittest.main()
