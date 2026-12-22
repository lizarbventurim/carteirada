"""Reserva, meta de aporte, comparação com CDI/IPCA e relatório do mês."""
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import acompanhamento as a  # noqa: E402
import db  # noqa: E402


def mov(data, tipo, valor, obs=""):
    return {"ticker": "X", "data": data, "tipo": tipo, "valor_total": valor, "quantidade": 1, "preco_unitario": valor, "observacao": obs}


class Acompanhamento(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "t.db")
        self.antes = db.get_db_path()
        os.environ["CARTEIRADA_DB_PATH"] = self.db
        db.set_db_path(self.db)
        db.init_db()

    def tearDown(self):
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        db.set_db_path(self.antes)
        self.dir.cleanup()

    def test_reserva_diz_quantos_meses_cobre(self):
        self.assertTrue(a.salvar({"gasto_mensal": "2.000,00", "reserva_meses": "6", "reserva_ativos": [1]})["ok"])
        r = a.reserva([{"id": 1, "valor_atual": 5000}, {"id": 2, "valor_atual": 9000}])
        self.assertEqual((r["atual"], r["cobre_meses"], r["alvo"], r["falta"]), (5000, 2.5, 12000, 7000))
        self.assertFalse(a.salvar({"gasto_mensal": "muito"})["ok"])

    def test_salvar_a_meta_nao_apaga_a_reserva(self):
        a.salvar({"gasto_mensal": 1000})
        a.salvar({"aporte_meta": "500"})
        c = a.config()
        self.assertEqual((c["gasto_mensal"], c["aporte_meta"]), (1000, 500))

    def test_aporte_desconta_o_que_saiu_e_ignora_posicao_inicial(self):
        a.salvar({"aporte_meta": 1000})
        movs = [mov("2026-12-02", "compra", 800), mov("2026-12-05", "aporte", 400), mov("2026-12-09", "venda", 200),
                mov("2026-12-10", "compra", 9999, "posição inicial (já estava na carteira)"), mov("2026-11-03", "compra", 300)]
        m = a.aportes(hoje=date(2026, 12, 22), movs=movs)["meses"]
        self.assertEqual((m[0]["entrou"], m[0]["saiu"], m[0]["liquido"], m[0]["pct"]), (1200, 200, 1000, 100.0))
        self.assertEqual((m[1]["mes"], m[1]["liquido"], len(m)), ("2026-11", 300, 6))

    def test_comparacao_so_acumula_mes_com_os_tres_numeros(self):
        meses = [{"mes": "2026-10", "rentabilidade_pct": 10.0, "cdi_pct": 1.0},
                 {"mes": "2026-11", "rentabilidade_pct": 10.0, "cdi_pct": 1.0},
                 {"mes": "2026-12", "rentabilidade_pct": -50.0, "cdi_pct": 0.7, "parcial": True}]
        r = a.comparar(meses, {"2026-10": 1.0, "2026-11": 1.0}, hoje=date(2026, 12, 22))
        ano = r["periodos"][0]
        self.assertEqual((ano["meses"], ano["carteira_pct"], ano["ipca_pct"]), (2, 21.0, 2.01))
        self.assertAlmostEqual(ano["real_pct"], 18.62)
        self.assertEqual(r["meses"][0]["mes"], "2026-12")

    def test_relatorio_escapa_texto_e_abre_sem_dados(self):
        d = {"mes": "2026-11", "parcial": False, "aporte": {"entrou": 10, "saiu": 0}, "meta": 0, "proventos": 1.5,
             "operacoes": [mov("2026-11-03", "compra", 10)], "rentabilidade": None, "ipca": None, "fechamento": None, "imposto": None}
        d["operacoes"][0]["ticker"] = "<x>"
        p = a.pagina(d)
        self.assertIn("Relatório de novembro de 2026", p)
        self.assertIn("&lt;x&gt;", p)
        self.assertIn("nada a pagar", p)


if __name__ == "__main__":
    unittest.main()
