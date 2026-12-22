"""Compra de cripto: total pago + quantidade, moeda da lista e corretora."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import cripto_ao_vivo  # noqa: E402
import db  # noqa: E402
import lancamentos  # noqa: E402


class CompraCripto(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "t.db")
        os.environ["CARTEIRADA_DB_PATH"] = self.db
        db.set_db_path(self.db)
        db.init_db()
        with db.conectar(self.db) as c:
            c.execute("DELETE FROM ativos")
        p = mock.patch("cripto_ao_vivo.bases_brl", return_value={"SOL", "BTC"})
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        self.dir.cleanup()

    def um(self, sql):
        with db.conectar(self.db) as c:
            return dict(c.execute(sql).fetchone())

    def test_preco_por_unidade_sai_do_total_pago(self):
        r = lancamentos.comprar_cripto("sol", "2026-12-16", "0,17965438", "57,41", "Nubank")
        self.assertTrue(r["ok"], r)
        a = self.um("SELECT ticker, nome, classe, quantidade, preco_medio FROM ativos")
        self.assertEqual((a["ticker"], a["nome"], a["classe"]), ("SOL", "Solana", "cripto"))
        self.assertAlmostEqual(a["quantidade"] * a["preco_medio"], 57.41, places=2)
        self.assertEqual(self.um("SELECT instituicao FROM movimentacoes")["instituicao"], "NUBANK")

    def test_recusa_moeda_fora_da_lista_e_valor_vazio(self):
        self.assertFalse(lancamentos.comprar_cripto("SOLANA", "2026-12-16", 1, 10)["ok"])
        self.assertFalse(lancamentos.comprar_cripto("SOL", "2026-12-16", 1, "")["ok"])

    def test_lista_traz_nome_e_esconde_moeda_de_pais(self):
        precos = [{"symbol": "EURBRL", "price": "6"}, {"symbol": "ZZZBRL", "price": "1"}, {"symbol": "SOLBRL", "price": "329"}]
        with mock.patch("cripto_ao_vivo._get", return_value=precos):
            m = cripto_ao_vivo.moedas()
        self.assertEqual([x["codigo"] for x in m], ["SOL", "ZZZ"])
        self.assertEqual(m[0]["nome"], "Solana")


if __name__ == "__main__":
    unittest.main()
