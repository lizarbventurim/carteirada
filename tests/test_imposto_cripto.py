"""Imposto de cripto em corretora no Brasil: isenção de R$ 35 mil, 15% acima, sem compensar prejuízo, DARF 1897."""
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import db  # noqa: E402
import imposto  # noqa: E402

HOJE = date(2026, 12, 22)


def mov(tk, dia, tipo, qtd, px, corretora="NUBANK"):
    return {"ticker": tk, "data": dia, "tipo": tipo, "quantidade": qtd, "preco_unitario": px, "valor_total": qtd * px, "custos": 0, "instituicao": corretora}


class ImpostoCripto(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "t.db")
        os.environ["CARTEIRADA_DB_PATH"] = self.db
        db.set_db_path(self.db)
        db.init_db()

    def tearDown(self):
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        self.dir.cleanup()

    def mes(self, movs, mes="2026-06"):
        r = imposto.apurar(2026, movs=movs, hoje=HOJE)
        return r, next(m for m in r["meses"] if m["mes"] == mes)

    def test_reconhece_cripto_mesmo_depois_de_vender_tudo(self):
        self.assertEqual(imposto.classificar("SOL")["categoria"], "cripto")

    def test_ate_35_mil_no_mes_e_isento(self):
        r, m = self.mes([mov("SOL", "2026-05-04", "compra", 100, 200), mov("SOL", "2026-06-10", "venda", 100, 350)])
        self.assertIsNone(m["darf"])
        self.assertIsNone(m["darf_cripto"])
        self.assertEqual((m["cripto"]["isento"], m["cripto"]["ganho_isento"]), (True, 15000.0))
        self.assertEqual(r["resumo"]["darf_total"], 0)

    def test_acima_de_35_mil_paga_15_por_cento_sem_abater_prejuizo(self):
        r, m = self.mes([mov("SOL", "2026-05-04", "compra", 100, 200), mov("BTC", "2026-05-04", "compra", 1, 300000),
                         mov("SOL", "2026-06-10", "venda", 100, 500), mov("BTC", "2026-06-10", "venda", 0.1, 250000)])
        d = m["darf_cripto"]
        self.assertEqual((d["valor"], d["codigo"], d["vencimento"]), (4500.0, "1897", "2026-07-31"))
        self.assertIsNone(m["darf"])
        self.assertEqual(m["categorias"]["comum"]["resultado"], 0)
        self.assertEqual(m["vendas_total"], 0)
        self.assertEqual((r["resumo"]["darf_total"], r["resumo"]["darfs"]), (4500.0, 1))

    def test_antes_do_codigo_novo_usa_4600(self):
        _, m = self.mes([mov("SOL", "2026-01-05", "compra", 100, 200), mov("SOL", "2026-03-10", "venda", 100, 500)], "2026-03")
        self.assertEqual(m["darf_cripto"]["codigo"], "4600")

    def test_compra_e_venda_no_mesmo_dia_nao_vira_day_trade(self):
        _, m = self.mes([mov("SOL", "2026-06-10", "compra", 100, 400), mov("SOL", "2026-06-10", "venda", 100, 500)])
        self.assertEqual(m["categorias"]["day_trade"]["resultado"], 0)
        self.assertEqual(m["cripto"]["resultado"], 10000.0)

    def test_corretora_de_fora_avisa(self):
        r, _ = self.mes([mov("SOL", "2026-05-04", "compra", 1, 200, "BINANCE"), mov("SOL", "2026-06-10", "venda", 1, 300, "BINANCE")])
        self.assertTrue(any("exterior" in a for a in r["avisos"]))


if __name__ == "__main__":
    unittest.main()
