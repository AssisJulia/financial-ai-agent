"""Testes unitarios da extracao de pistas, sem usar o gabarito de 200 pedidos."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from interpretar_pedidos import (catalogo_fornecedores, interpretar_texto, extrair_data, extrair_valor)


class TestInterpretacao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogo = catalogo_fornecedores([
            "EMPRESA EXEMPLO LTDA", "BETA & GAMA COMERCIO ME", "DELTA LOGISTICA LTDA",
            "ALFA & OMEGA SUPRIMENTOS LTDA", "ORION TELECOM ME",
        ])

    def interpretar(self, texto, quando="2026-11-24 17:34"):
        return interpretar_texto(texto, quando, self.catalogo)

    def test_data_br_sem_ano(self):
        p = self.interpretar("Pix para Empresa Exemplo Ltda do 16/10 no valor de 27.907,02")
        self.assertEqual(p["data_pagamento_pedida"], "2026-10-16")
        self.assertEqual(p["valor_pedido"], "27907.02")
        self.assertEqual(p["fornecedor_candidato"], "EMPRESA EXEMPLO LTDA")  # nome do catalogo, preservado

    def test_data_por_extenso(self):
        p = self.interpretar("Pagamento em 1 de janeiro para a Beta & Gama Comercio ME de 1.170,99")
        self.assertEqual(p["data_pagamento_pedida"], "2026-01-01")

    def test_iso(self):
        self.assertEqual(extrair_data("feito em 2026-08-14", "2026-11-12")[0], "2026-08-14")

    def test_ontem_usa_data_do_pedido(self):
        p = self.interpretar("comprovante da Alfa & Omega Suprimentos Ltda que saiu ontem", "2026-11-16T10:03:00-03:00")
        self.assertEqual(p["data_pagamento_pedida"], "2026-11-15")
        self.assertEqual(p["status_data"], "RELATIVA_ONTEM")

    def test_mes_isolado_nao_inventa_dia(self):
        p = self.interpretar("Comprovante da Delta Logistica Ltda referente a julho")
        self.assertEqual(p["data_pagamento_pedida"], "")
        self.assertEqual(p["mes_referencia"], "07")
        self.assertEqual(p["status_data"], "MES_APENAS")

    def test_folha_mes_ano_sem_dia(self):
        p = self.interpretar("Comprovante da folha de 07/2026? Valor 1.292.830,71")
        self.assertEqual(p["tipo_solicitacao"], "FOLHA")
        self.assertEqual(p["mes_referencia"], "07")
        self.assertEqual(p["data_pagamento_pedida"], "")
        self.assertEqual(p["valor_pedido"], "1292830.71")

    def test_valor_mil_aproximado(self):
        valor, tipo = extrair_valor("uns R$ 15,4 mil")
        self.assertEqual(valor, "15400.00")
        self.assertEqual(tipo, "APROXIMADO_MIL")

    def test_valor_mil_pequeno(self):
        self.assertEqual(extrair_valor("uns R$ 0,6 mil")[0], "600.00")

    def test_ano_nao_inventa_dia(self):
        self.assertNotEqual(extrair_data("folha de 07/2026", "2026-11-02")[2], "EXATA")

    def test_data_invalida_sinalizada(self):
        self.assertEqual(extrair_data("pagamento de 31/02", "2026-11-01")[2], "INVALIDA")

    def test_nenhum_fornecedor_inventado(self):
        p = self.interpretar("Preciso do comprovante da Emprsa Zzz Ltda")
        self.assertEqual(p["fornecedor_candidato"], "")
        self.assertEqual(p["status_fornecedor"], "NAO_RECONHECIDO")

    def test_sem_pistas(self):
        self.assertEqual(self.interpretar("Oi, podem ajudar?")["extracao_estado"], "SEM_PISTAS")

    def test_protocolo(self):
        self.assertEqual(self.interpretar("PAG2026000123")["protocolo_pedido"], "PAG-2026-000123")


if __name__ == "__main__":
    unittest.main()
