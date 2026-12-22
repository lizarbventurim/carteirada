"""Backup antes de importar e a volta atrás."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import db  # noqa: E402
import desfazer  # noqa: E402


class Voltar(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "t.db")
        os.environ["CARTEIRADA_DB_PATH"] = self.db
        db.set_db_path(self.db)
        db.init_db()
        with db.conectar(self.db) as c:
            c.execute("DELETE FROM ativos")
        self.ativo("ANTIGO3")

    def tearDown(self):
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        self.dir.cleanup()

    def ativo(self, tk):
        with db.conectar(self.db) as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, criado_em) VALUES (?,?,?,?,1,1,?)",
                      (tk, tk, "acao_br", "x", db.agora_iso()))

    def tickers(self):
        with db.conectar(self.db) as c:
            return sorted(r["ticker"] for r in c.execute("SELECT ticker FROM ativos"))

    def test_volta_ao_estado_de_antes_e_volta_da_volta(self):
        with desfazer.ponto("Importar extrato", self.db):
            self.ativo("NOVO3")
        [p] = desfazer.listar(self.db)
        self.assertEqual(p["rotulo"], "Importar extrato")
        self.assertTrue(desfazer.voltar(p["id"], self.db)["ok"])
        self.assertEqual(self.tickers(), ["ANTIGO3"])
        redo = desfazer.listar(self.db)[0]
        self.assertIn("voltar", redo["rotulo"])
        desfazer.voltar(redo["id"], self.db)
        self.assertEqual(self.tickers(), ["ANTIGO3", "NOVO3"])

    def test_importacao_que_nao_muda_nada_nao_ocupa_lugar(self):
        with desfazer.ponto("Repetido", self.db):
            pass
        self.assertEqual(desfazer.listar(self.db), [])

    def test_guarda_so_as_cinco_ultimas(self):
        for i in range(7):
            with desfazer.ponto(f"n{i}", self.db):
                self.ativo(f"T{i}AA3")
        self.assertEqual([p["rotulo"] for p in desfazer.listar(self.db)], ["n6", "n5", "n4", "n3", "n2"])

    def test_nao_aceita_caminho_de_fora(self):
        self.assertFalse(desfazer.voltar("../t.db", self.db)["ok"])


if __name__ == "__main__":
    unittest.main()
