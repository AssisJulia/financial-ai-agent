"""Testes de leitura XML, TXT e Excel com dados ficticios.

Nao usa a base privada do case e nao cria artefatos dentro do projeto.
Os testes de ponta a ponta escrevem apenas em diretorios temporarios.
"""

import csv
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook
from openpyxl.utils.datetime import to_excel

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import leitor_xml
import leitor_txt
import leitor_excel


class TestLeituraXML(unittest.TestCase):
    def test_normaliza_layout_v1_e_segunda_via(self):
        elemento = ET.fromstring(
            '<pagamento><protocolo>PAG-2026-001</protocolo>'
            '<dataPagamento>2026-03-10</dataPagamento><valor>150.00</valor>'
            '<favorecido><nome>Empresa Ficticia</nome><cnpj>12345678000199</cnpj></favorecido>'
            '<centroCusto>CC-TI</centroCusto><tipo>PIX</tipo>'
            '<segundaVia emitidoEm="2026-03-11"/></pagamento>'
        )
        registro = leitor_xml.normalizar_registro(elemento, "exemplo.xml")
        self.assertEqual(registro["layout"], "XML_V1")
        self.assertEqual(registro["via"], "2")
        self.assertEqual(registro["cnpj"], "12345678000199")
        self.assertEqual(registro["arquivo_origem"], "exemplo.xml")

    def test_normaliza_layout_v2(self):
        elemento = ET.fromstring(
            '<Registro protocolo="PAG-2026-002" data="2026-03-10" '
            'vlr="350.00" forma="TED" via="1">'
            '<Fav cnpj="98765432000111">Outro Fornecedor</Fav><CC>CC-JUR</CC></Registro>'
        )
        registro = leitor_xml.normalizar_registro(elemento, "v2.xml")
        self.assertEqual(registro["layout"], "XML_V2")
        self.assertEqual(registro["fornecedor"], "Outro Fornecedor")
        self.assertEqual(registro["centro_custo"], "CC-JUR")

    def test_le_xml_bem_formado(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "bom.xml"
            arquivo.write_text(
                '<raiz><pagamento><protocolo>PAG-1</protocolo></pagamento></raiz>',
                encoding="utf-8",
            )
            elementos, invalidos, erro, corrigidos = leitor_xml.ler_arquivo_xml(arquivo)
            self.assertEqual(len(elementos), 1)
            self.assertEqual((invalidos, erro, corrigidos), (0, None, 0))

    def test_recupera_ampersand_xml_malformado(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "quebrado.xml"
            arquivo.write_text(
                '<raiz><pagamento><protocolo>PAG-1</protocolo>'
                '<favorecido><nome>A & B</nome></favorecido></pagamento></raiz>',
                encoding="utf-8",
            )
            elementos, invalidos, erro, corrigidos = leitor_xml.ler_arquivo_xml(arquivo)
            self.assertEqual(len(elementos), 1)
            self.assertEqual(invalidos, 0)
            self.assertIsNotNone(erro)
            self.assertEqual(corrigidos, 1)
            self.assertEqual(elementos[0].findtext("favorecido/nome"), "A & B")

    def test_fragmento_xml_irrecuperavel_e_rejeitado(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "irrecuperavel.xml"
            arquivo.write_text(
                '<raiz><pagamento><protocolo>PAG-1</pagamento></raiz>',
                encoding="utf-8",
            )
            elementos, invalidos, erro, corrigidos = leitor_xml.ler_arquivo_xml(arquivo)
            self.assertEqual(elementos, [])
            self.assertEqual(invalidos, 1)
            self.assertIsNotNone(erro)
            self.assertEqual(corrigidos, 0)


class TestLeituraTXT(unittest.TestCase):
    def test_detecta_windows_1252_sem_substituir_caracteres(self):
        texto, codificacao = leitor_txt.identificar_codificacao("Ação".encode("cp1252"))
        self.assertEqual(texto, "Ação")
        self.assertEqual(codificacao, "Windows-1252")

    def test_identifica_tres_layouts(self):
        self.assertEqual(leitor_txt.identificar_layout("protocolo;data;valor"), "TXT_PONTO_VIRGULA")
        self.assertEqual(leitor_txt.identificar_layout("20260107|Fornecedor|..."), "TXT_BARRA")
        self.assertEqual(leitor_txt.identificar_layout("20260107" + " " * 95), "TXT_FIXO")

    def test_barra_com_separador_extra_recuperavel(self):
        linha = (
            "20260107||Fornecedor Ficticio|12345678000199|145.00|PIX|"
            "CC-TI|PAG-2026-001|1|123456789"
        )
        registro, motivo = leitor_txt.ler_campos(linha, "TXT_BARRA")
        self.assertIsNone(motivo)
        self.assertEqual(registro["protocolo"], "PAG-2026-001")
        self.assertEqual(registro["conta_final4"], "6789")

    def test_linha_com_colunas_incompletas_e_rejeitada(self):
        registro, motivo = leitor_txt.ler_campos("20260107|Fornecedor|123", "TXT_BARRA")
        self.assertIsNone(registro)
        self.assertIn("quantidade_colunas", motivo)

    def test_largura_fixa_invalida_e_rejeitada(self):
        registro, motivo = leitor_txt.ler_campos("20260107" + " " * 20, "TXT_FIXO")
        self.assertIsNone(registro)
        self.assertIn("largura_", motivo)

    def test_nao_preserva_dados_bancarios_completos(self):
        self.assertEqual(leitor_txt.conta_final4("123.45678-90", "PIX"), "7890")
        self.assertEqual(leitor_txt.conta_final4("BOL:123456789", "BOLETO"), "")

    def test_processa_arquivo_txt_e_gera_diagnostico(self):
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta)
            entrada = base / "txt"
            entrada.mkdir()
            (entrada / "amostra.txt").write_text(
                "protocolo;data;valor;fornecedor;cnpj;centro_custo;forma;conta;via\n"
                "PAG-2026-001;2026-03-10;145.00;Empresa Teste;12345678000199;CC-TI;PIX;123456789;1\n"
                "TOTAL;1\n",
                encoding="utf-8",
            )
            with patch.object(leitor_txt, "PASTA_TXT", entrada), \
                 patch.object(leitor_txt, "PASTA_PROCESSADA", base / "out"), \
                 patch.object(leitor_txt, "PASTA_RESULTADOS", base / "reports"):
                leitor_txt.processar_txt()
            with (base / "out" / "comprovantes_txt.csv").open(encoding="utf-8-sig", newline="") as f:
                linhas = list(csv.DictReader(f))
            relatorio = json.loads((base / "reports" / "diagnostico_txt.json").read_text(encoding="utf-8"))
            self.assertEqual(len(linhas), 1)
            self.assertEqual(linhas[0]["conta_final4"], "6789")
            self.assertNotIn("123456789", (base / "out" / "comprovantes_txt.csv").read_text(encoding="utf-8-sig"))
            self.assertEqual(relatorio["linhas_de_controle_ignoradas"], 2)


class TestLeituraExcel(unittest.TestCase):
    def test_identifica_cabecalho_deslocado(self):
        linhas = [
            ("RELATORIO",),
            ("Protocolo", "Data pagamento", "Valor pago", "Fornecedor", "CNPJ", "Centro de custo", "Forma", "Conta destino"),
        ]
        numero, mapa = leitor_excel.identificar_cabecalho(linhas)
        self.assertEqual(numero, 2)
        self.assertEqual(mapa["protocolo"], 0)
        self.assertEqual(mapa["centro_custo"], 5)

    def test_data_excel_serial(self):
        wb = Workbook()
        esperado = date(2026, 3, 10)
        numero = to_excel(datetime(2026, 3, 10), epoch=wb.epoch)
        self.assertEqual(leitor_excel.data_excel(numero, wb.epoch), esperado.isoformat())

    def test_conta_reduzida_a_quatro_digitos(self):
        self.assertEqual(leitor_excel.conta_final4("123456789", "PIX"), "6789")
        self.assertEqual(leitor_excel.conta_final4("BOL:123456789", "BOLETO"), "")

    def test_processa_xlsx_com_cabecalho_na_terceira_linha(self):
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta)
            entrada = base / "excel"
            entrada.mkdir()
            wb = Workbook()
            ws = wb.active
            ws.title = "Pagamentos"
            ws.append(["Demonstrativo ficticio"])
            ws.append([""])
            ws.append(["Protocolo", "Data pagamento", "Valor pago", "Fornecedor", "CNPJ", "Centro de custo", "Forma", "Conta destino", "Via"])
            ws.append(["PAG-2026-001", datetime(2026, 3, 10), 145.0, "Empresa Teste", "12345678000199", "CC-TI", "PIX", "123456789", "1"])
            ws_capa = wb.create_sheet("Capa")
            ws_capa.append(["Resumo sem dados de pagamento"])
            wb.save(entrada / "amostra.xlsx")
            wb.close()
            with patch.object(leitor_excel, "PASTA_EXCEL", entrada), \
                 patch.object(leitor_excel, "SAIDA", base / "out"), \
                 patch.object(leitor_excel, "RESULTADOS", base / "reports"):
                leitor_excel.processar_excel()
            with (base / "out" / "comprovantes_excel.csv").open(encoding="utf-8-sig", newline="") as f:
                linhas = list(csv.DictReader(f))
            relatorio = json.loads((base / "reports" / "diagnostico_excel.json").read_text(encoding="utf-8"))
            self.assertEqual(len(linhas), 1)
            self.assertEqual(linhas[0]["protocolo"], "PAG-2026-001")
            self.assertEqual(linhas[0]["data"], "2026-03-10")
            self.assertEqual(linhas[0]["conta_final4"], "6789")
            self.assertEqual(relatorio["registros_lidos"], 1)
            self.assertEqual(len(relatorio["abas_ignoradas"]), 1)


if __name__ == "__main__":
    unittest.main()
