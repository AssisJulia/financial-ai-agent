"""Testes unitarios para src/normalizar_comprovantes.py (biblioteca padrao)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from normalizar_comprovantes import (
    normalizar_data,
    normalizar_protocolo,
    normalizar_valor,
    normalizar_registro,
)


class TesteNormalizacao(unittest.TestCase):
    def test_protocolo_com_hifen(self):
        self.assertEqual(normalizar_protocolo("PAG-2026-002989"), ("PAG-2026-002989", None))

    def test_protocolo_sem_hifen(self):
        self.assertEqual(normalizar_protocolo("PAG2026139293"), ("PAG-2026-139293", None))

    def test_protocolo_desconhecido_nao_adivinhado(self):
        self.assertEqual(normalizar_protocolo("2026-77")[0], "")

    def test_data_iso_br_abreviada_fixa(self):
        valores = ["07-jan-2026", "07/01/26", "2026-01-07", "20260107", "07/01/2026"]
        for valor in valores:
            with self.subTest(valor=valor):
                self.assertEqual(normalizar_data(valor), ("2026-01-07", None))

    def test_data_invalida(self):
        valor, erro = normalizar_data("31/02/26")
        self.assertEqual(valor, "")
        self.assertEqual(erro, "data_calendario_invalida")

    def test_valor_moeda_brasileira(self):
        self.assertEqual(normalizar_valor("R$ 1.500,50"), ("1500.50", None))

    def test_valor_moeda_americana(self):
        self.assertEqual(normalizar_valor("1,500.50"), ("1500.50", None))

    def test_valor_centavos_largura_fixa(self):
        self.assertEqual(normalizar_valor("0000000816588", "TXT_FIXO"), ("8165.88", None))

    def test_valor_negativo_sinalizado(self):
        self.assertEqual(normalizar_valor("-000000727004", "TXT_FIXO"), ("-7270.04", "valor_nao_positivo"))

    def test_valor_ambiguo_nao_inferido(self):
        valor, erro = normalizar_valor("1.234")
        self.assertEqual(valor, "")
        self.assertEqual(erro, "valor_separador_ambiguo")

    def test_cc_ausente_fica_pendente(self):
        r = {
            "protocolo": "PAG-2026-000001", "data": "2026-03-10", "valor": "100.00",
            "fornecedor": "Empresa X", "centro_custo": "", "layout": "XML_V1",
            "origem": "XML", "via": "1", "forma": "PIX",
        }
        novo, _ = normalizar_registro(r)
        self.assertEqual(novo["situacao_qualidade"], "PENDENTE_CADASTRO")

    def test_valor_negativo_bloqueia_auto_envio(self):
        r = {
            "protocolo": "PAG-2026-000001", "data": "2026-03-10", "valor": "-100.00",
            "fornecedor": "Empresa X", "centro_custo": "CC-TEC-01", "layout": "XML_V1",
            "origem": "XML", "via": "1", "forma": "PIX",
        }
        novo, _ = normalizar_registro(r)
        self.assertEqual(novo["situacao_qualidade"], "REVISAR")


if __name__ == "__main__":
    unittest.main()
