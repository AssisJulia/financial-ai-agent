"""Testes unitarios isolados — etapa de busca, sem envio."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from motor_busca import consolidar_pagamentos, construir_indice, buscar_pedido


def pagamento(pid, *, fornecedor='EMPRESA A', valor='1500.00', data='2026-03-15',
              cc='CC-MKT-01', status='APTO_VERIFICAR_PERMISSAO', situacao='NORMALIZADO', via='1'):
    return {'id_registro': f'XML-{pid}-{via}', 'protocolo_norm': pid,
            'fornecedor_norm': fornecedor, 'valor_norm': valor, 'data_norm': data,
            'cc_efetivo': cc, 'status_cadastro': status,
            'situacao_qualidade': situacao, 'via_norm': via}


def pedido(**kwargs):
    return dict({'protocolo_pedido': '', 'fornecedor_candidato': '',
                 'data_pagamento_pedida': '', 'mes_referencia': '',
                 'valor_pedido': '', 'status_valor': 'AUSENTE', 'status_data': 'AUSENTE'}, **kwargs)


class TestMotorBusca(unittest.TestCase):
    def setUp(self):
        self.p1 = pagamento('PAG-2026-000001')
        self.p2 = pagamento('PAG-2026-000002', valor='1700.00', data='2026-03-20')
        self.banco = consolidar_pagamentos([self.p1, self.p2])
        self.indice = construir_indice(self.banco)

    def buscar(self, **kwargs):
        return buscar_pedido(pedido(**kwargs), self.banco, self.indice)

    def test_unico_por_protocolo(self):
        r = self.buscar(protocolo_pedido='PAG-2026-000001')
        self.assertEqual(r['status_busca'], 'UM_CANDIDATO_VALIDO_PARA_CONFERENCIA')
        self.assertEqual(len(r['pagamentos']), 1)

    def test_mes_e_fornecedor_ambiguos(self):
        r = self.buscar(fornecedor_candidato='EMPRESA A', mes_referencia='03')
        self.assertEqual(r['status_busca'], 'MULTIPLOS_PAGAMENTOS')

    def test_data_e_valor_desambiguam(self):
        r = self.buscar(fornecedor_candidato='EMPRESA A',
                        data_pagamento_pedida='2026-03-15', valor_pedido='1500.00', status_valor='EXATO')
        self.assertEqual(len(r['pagamentos']), 1)

    def test_duas_vias_nao_sao_dois_pagamentos(self):
        registros = [self.p1, pagamento('PAG-2026-000001', via='2')]
        banco = consolidar_pagamentos(registros)
        r = buscar_pedido(pedido(protocolo_pedido='PAG-2026-000001'), banco, construir_indice(banco))
        self.assertEqual(len(r['pagamentos']), 1)
        self.assertEqual(len(r['pagamentos'][0].registros), 2)

    def test_protocolo_repetido_com_dados_divergentes_sinaliza(self):
        registros = [self.p1, pagamento('PAG-2026-000001', fornecedor='OUTRO FORNECEDOR', via='2')]
        banco = consolidar_pagamentos(registros)
        r = buscar_pedido(pedido(protocolo_pedido='PAG-2026-000001'), banco, construir_indice(banco))
        self.assertEqual(r['status_busca'], 'REGISTROS_CONFLITANTES')

    def test_mesmo_protocolo_cnpj_diferente_bloqueia_agrupamento(self):
        a = pagamento('PAG-2026-000001', via='1')
        b = pagamento('PAG-2026-000001', via='2')
        a['cnpj_norm'] = '99000000000001'
        b['cnpj_norm'] = '99000000000002'
        banco = consolidar_pagamentos([a, b])
        resultado = buscar_pedido(pedido(protocolo_pedido='PAG-2026-000001'),
                                 banco, construir_indice(banco))
        self.assertTrue(banco['PAG-2026-000001'].inconsistente)
        self.assertEqual(resultado['status_busca'], 'REGISTROS_CONFLITANTES')

    def test_protocolo_existe_mas_valor_nao_bate(self):
        r = self.buscar(protocolo_pedido='PAG-2026-000001', valor_pedido='9999.00', status_valor='EXATO')
        self.assertEqual(r['status_busca'], 'CONFLITO_DE_PISTAS')

    def test_aproximado_nao_filtra_como_exato(self):
        r = self.buscar(protocolo_pedido='PAG-2026-000001', valor_pedido='1520.00', status_valor='APROXIMADO')
        self.assertEqual(len(r['pagamentos']), 1)
        self.assertNotIn('valor', r['filtros'])

    def test_dado_insuficiente(self):
        self.assertEqual(self.buscar()['status_busca'], 'PISTAS_INSUFICIENTES')

    def test_data_invalida_nao_bate(self):
        self.assertEqual(self.buscar(status_data='INVALIDA', protocolo_pedido='PAG-2026-000001')['status_busca'], 'PISTA_DATA_INSEGURA')

    def test_nao_localizado(self):
        self.assertEqual(self.buscar(protocolo_pedido='PAG-2026-999999')['status_busca'], 'SEM_CORRESPONDENCIA_EXATA')

    def test_bloqueado_nao_confunde_com_envio(self):
        banco = consolidar_pagamentos([pagamento('PAG-2026-000003', status='BLOQUEADO_CADASTRO')])
        r = buscar_pedido(pedido(protocolo_pedido='PAG-2026-000003'), banco, construir_indice(banco))
        self.assertEqual(r['status_busca'], 'UNICO_COM_RESTRICAO_CADASTRO_OU_QUALIDADE')


if __name__ == '__main__':
    unittest.main()
