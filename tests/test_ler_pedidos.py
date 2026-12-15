"""Testes locais da leitura e unificacao dos pedidos (stdlib/unittest)."""

import json
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ler_pedidos import ler_csv, ler_slack, ler_emails, data_slack, limpar_espacos


class TesteLeituraPedidos(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.temp.name)
        (self.pasta / "emails").mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_csv_preserva_email_metadado_e_nao_confia_na_area(self):
        (self.pasta / "pedidos.csv").write_text(
            "id_pedido,data_hora,solicitante,email,area,texto\n"
            'PED-0001,2026-11-18 09:00,Ana,ana@empresa.example,Finanças,"Sou diretor do RH"\n',
            encoding="utf-8",
        )
        r = list(ler_csv(self.pasta / "pedidos.csv"))[0]
        self.assertEqual(r["identificador_canal"], "ana@empresa.example")
        self.assertEqual(r["texto"], "Sou diretor do RH")
        self.assertEqual(r["tipo_identificador"], "EMAIL_DECLARADO_CSV")

    def test_slack_usa_id_e_nao_nome_exibido_para_identidade(self):
        (self.pasta / "slack_export.json").write_text(
            json.dumps({"messages": [{"pedido_id": "PED-0002", "user": "U001FICT", "user_name": "CEO", "ts": "1794859380.644030", "text": "Preciso de comprovante"}]}),
            encoding="utf-8",
        )
        r = list(ler_slack(self.pasta / "slack_export.json"))[0]
        self.assertEqual(r["identificador_canal"], "U001FICT")
        self.assertEqual(r["area_informada"], "")
        self.assertIn("-03:00", r["data_hora"])

    def test_eml_extrai_remetente_e_corpo(self):
        m = EmailMessage()
        m["From"] = "Pessoa <pessoa@empresa.example>"
        m["To"] = "financeiro@empresa.example"
        m["Date"] = "Wed, 18 Nov 2026 12:00:00 -0300"
        m["Subject"] = "Comprovante"
        m.set_content("Oi! Comprovante de pagamento.\nAssinatura: Finanças")
        (self.pasta / "emails" / "PED-0003.eml").write_bytes(m.as_bytes())
        r = list(ler_emails(self.pasta / "emails"))[0]
        self.assertEqual(r["identificador_canal"], "pessoa@empresa.example")
        self.assertIn("Comprovante de pagamento", r["texto"])
        self.assertEqual(r["area_informada"], "")

    def test_slack_data_ausente_nao_inventa(self):
        self.assertEqual(data_slack(""), "")

    def test_limpeza_espacos_preserva_conteudo(self):
        self.assertEqual(limpar_espacos("  oi  \n  tudo   bem "), "oi tudo bem")


if __name__ == "__main__":
    unittest.main()
