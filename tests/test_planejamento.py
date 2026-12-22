"""Planejamento: vencimentos da renda fixa, objetivos e fechamento do mês. Tudo com banco temporário e números inventados."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import db  # noqa: E402
import planejamento as pl  # noqa: E402

HOJE = date(2026, 3, 15)


def item(i, ticker, valor, venc="", classe="renda_fixa"):
    return {"id": i, "ticker": ticker, "nome": ticker.title(), "classe": classe, "valor_atual": valor, "data_vencimento": venc}


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = os.path.join(d.name, "t.db")
        db.init_db(self.db)
        with db.conectar(self.db) as c:   # sem os exemplos de fábrica: só o que o teste põe
            c.execute("DELETE FROM ativos")
            c.execute("DELETE FROM snapshots_patrimonio")


class Vencimentos(unittest.TestCase):
    def test_ordena_pelo_que_vence_primeiro_e_marca_o_que_esta_perto(self):
        v = pl.vencimentos([item(1, "LONGE", 100, "2029-01-01"), item(2, "PERTO", 50, "2026-04-01"),
                            item(3, "VENCIDO", 10, "2026-03-01"), item(4, "LIQUIDEZ", 30), item(5, "ACAO3", 9, "", "acao_br")], HOJE)
        self.assertEqual([x["ticker"] for x in v["com_data"]], ["VENCIDO", "PERTO", "LONGE"])
        self.assertEqual([x["situacao"] for x in v["com_data"]], ["vencido", "perto", "longe"])
        self.assertEqual(v["com_data"][1]["dias"], 17)
        self.assertEqual([x["ticker"] for x in v["sem_data"]], ["LIQUIDEZ"])
        self.assertEqual(v["avisar"], 2)

    def test_data_invalida_conta_como_sem_data(self):
        v = pl.vencimentos([item(1, "X", 1, "31/12/2026")], HOJE)
        self.assertEqual((v["com_data"], len(v["sem_data"])), ([], 1))


class Objetivos(Base):
    ITENS = [item(1, "CAIXINHA", 600.0), item(2, "TESOURO", 400.0), item(3, "ACAO3", 100.0, classe="acao_br")]

    def test_soma_o_que_tem_e_diz_quanto_falta_por_mes(self):
        r = pl.salvar_objetivo({"nome": " Reserva ", "meta": "1.600,00", "prazo": "2026-08-01", "ativos": [1, 2]}, self.db)
        self.assertTrue(r["ok"], r)
        o = pl.objetivos(self.ITENS, HOJE, self.db)[0]
        self.assertEqual((o["nome"], o["atual"], o["falta"], o["pct"]), ("Reserva", 1000.0, 600.0, 62.5))
        self.assertEqual((o["meses"], o["por_mes"]), (5, 120.0))

    def test_ativo_fica_em_um_objetivo_so(self):
        a = pl.salvar_objetivo({"nome": "A", "meta": 100, "ativos": [1]}, self.db)["id"]
        b = pl.salvar_objetivo({"nome": "B", "meta": 100, "ativos": [1]}, self.db)["id"]
        por_id = {o["id"]: o["ativos"] for o in pl.objetivos(self.ITENS, HOJE, self.db)}
        self.assertEqual((por_id[a], por_id[b]), ([], [1]))

    def test_editar_e_excluir(self):
        i = pl.salvar_objetivo({"nome": "A", "meta": 100, "ativos": [1, 2]}, self.db)["id"]
        pl.salvar_objetivo({"id": i, "nome": "A2", "meta": 500, "ativos": [2]}, self.db)
        o = pl.objetivos(self.ITENS, HOJE, self.db)
        self.assertEqual((len(o), o[0]["nome"], o[0]["atual"], o[0]["por_mes"]), (1, "A2", 400.0, None))
        self.assertTrue(pl.excluir_objetivo(i, self.db)["ok"])
        self.assertEqual(pl.objetivos(self.ITENS, HOJE, self.db), [])
        self.assertFalse(pl.excluir_objetivo(i, self.db)["ok"])

    def test_recusa_nome_vazio_meta_invalida_e_prazo_torto(self):
        for d in ({"nome": "", "meta": 10}, {"nome": "A", "meta": "abc"}, {"nome": "A", "meta": 0},
                  {"nome": "A", "meta": 10, "prazo": "amanhã"}):
            self.assertFalse(pl.salvar_objetivo(d, self.db)["ok"], d)
        self.assertEqual(pl.objetivos(self.ITENS, HOJE, self.db), [])


class Fechamento(Base):
    def foto(self, dia, valor, investido):
        with db.conectar(self.db) as c:
            c.execute("INSERT INTO snapshots_patrimonio (data, valor_total_brl, total_investido_brl, criado_em) VALUES (?,?,?,?)",
                      (dia, valor, investido, dia))

    def test_separa_dinheiro_novo_de_valorizacao(self):
        self.foto("2026-01-31", 1000, 900)
        self.foto("2026-02-10", 1100, 1000)
        self.foto("2026-02-28", 1180, 1050)
        self.foto("2026-03-15", 1190, 1050)
        with mock.patch.object(pl, "_cdi", return_value=1.0):
            meses = pl.fechamentos({"2026-02": 7.5}, HOJE, self.db)
        fev = next(m for m in meses if m["mes"] == "2026-02")
        self.assertEqual((fev["inicio"], fev["fim"], fev["variacao"]), (1000, 1180, 180))
        self.assertEqual((fev["aportes"], fev["valorizacao"], fev["proventos"], fev["cdi_pct"]), (150, 30, 7.5, 1.0))
        self.assertEqual((fev["desde"], fev["ate"], fev["parcial"]), ("2026-01-31", "2026-02-28", False))
        self.assertEqual(meses[0]["mes"], "2026-03")   # o mais recente primeiro
        self.assertTrue(meses[0]["parcial"])

    def test_primeiro_mes_comeca_na_primeira_foto(self):
        self.foto("2026-03-10", 500, 500)
        self.foto("2026-03-15", 530, 500)
        with mock.patch.object(pl, "_cdi", return_value=None):
            m = pl.fechamentos({}, HOJE, self.db)[0]
        self.assertEqual((m["desde"], m["aportes"], m["valorizacao"]), ("2026-03-10", 0, 30))

    def test_sem_fotos_nao_inventa(self):
        self.assertEqual(pl.fechamentos({}, HOJE, self.db), [])


class RendaFixa(Base):
    ITENS = [{"id": 1, "ticker": "CAIXINHA", "classe": "renda_fixa", "valor_atual": 1210.0, "investido": 1150.0},
             {"id": 2, "ticker": "NOVA", "classe": "renda_fixa", "valor_atual": 500.0, "investido": 500.0},
             {"id": 3, "ticker": "ACAO3", "classe": "acao_br", "valor_atual": 99.0, "investido": 1.0}]

    def foto(self, dia, rf):
        with db.conectar(self.db) as c:
            c.execute("INSERT INTO snapshots_patrimonio (data, valor_total_brl, total_investido_brl, detalhe_json, criado_em) VALUES (?,0,0,?,?)",
                      (dia, json.dumps({"rf": rf} if rf is not None else {}), dia))

    def test_rendimento_do_mes_nao_conta_aplicacao_nova(self):
        self.foto("2026-02-28", {"CAIXINHA": [1020, 1000]})
        self.foto("2026-03-10", {"CAIXINHA": [1100, 1050]})
        r = pl.renda_fixa(self.ITENS, HOJE, self.db)
        self.assertEqual((r["total"], r["aplicado"], r["rendeu"]), (1710.0, 1650.0, 60.0))
        self.assertEqual((r["mes"], r["desde"]), (40.0, "2026-02-28"))   # lucro foi de 20 para 60; a aplicação nova não entra

    def test_sem_foto_anterior_a_hoje_ainda_nao_mede_o_mes(self):
        self.foto("2026-03-01", None)                 # foto antiga, sem o detalhe da renda fixa
        self.foto("2026-03-15", {"CAIXINHA": [1200, 1150]})
        r = pl.renda_fixa(self.ITENS, HOJE, self.db)
        self.assertEqual((r["mes"], r["desde"]), (None, None))

    def test_sem_renda_fixa_nao_aparece(self):
        self.assertIsNone(pl.renda_fixa(self.ITENS[2:], HOJE, self.db))


class CorrigirAplicado(Base):
    def test_corrigir_o_aplicado_nao_vira_dinheiro_novo_nem_perda_no_mes(self):
        with db.conectar(self.db) as c:
            c.execute("INSERT INTO snapshots_patrimonio (data, valor_total_brl, total_investido_brl, detalhe_json, criado_em) VALUES (?,?,?,?,?)",
                      ("2026-02-28", 1200, 1200, json.dumps({"rf": {"CAIXINHA": [1200, 1200]}}), "x"))
        pl.corrigir_aplicado("CAIXINHA", 1200, 1000, self.db)
        with db.conectar(self.db) as c:
            f = c.execute("SELECT total_investido_brl, detalhe_json FROM snapshots_patrimonio").fetchone()
        self.assertEqual(f["total_investido_brl"], 1000)
        self.assertEqual(json.loads(f["detalhe_json"])["rf"]["CAIXINHA"], [1200, 1000])


if __name__ == "__main__":
    unittest.main()
