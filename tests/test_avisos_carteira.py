"""Avisos de vencimento da renda fixa, DARF a pagar e provento que caiu."""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import alertas  # noqa: E402
import db  # noqa: E402
import imposto  # noqa: E402

AGORA = datetime(2026, 3, 20, 10, 0, tzinfo=alertas.BRT)
DARF = {"meses": [{"mes": "2026-02", "darf": {"valor": 57.3, "vencimento": "2026-03-27"}}]}


class Avisos(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "t.db")
        os.environ["CARTEIRADA_DB_PATH"] = self.db
        db.set_db_path(self.db)
        db.init_db()
        with db.conectar(self.db) as c:
            c.execute("DELETE FROM ativos")
            for tk, classe, venc in (("CDB X", "renda_fixa", "2026-04-05"), ("LONGE", "renda_fixa", "2028-01-01"), ("ABCD3", "acao_br", "")):
                c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, data_vencimento, criado_em) VALUES (?,?,?,?,1,100,?,?)",
                          (tk, tk, classe, "x", venc, db.agora_iso()))
            for chave, pag, st, valor in (("a", "2026-03-19", "PAGAMENTO_CONFIRMADO", 4.5), ("b", "2026-03-19", "PAGAMENTO_ANUNCIADO", 9.0),
                                          ("c", "2026-01-10", "PAGAMENTO_CONFIRMADO", 9.0)):
                c.execute("INSERT INTO proventos (ativo_id, emissor_id, ticker, tipo_evento, data_pagamento, valor_por_ativo, valor_liquido, status, status_pagamento, chave_dedup, data_coleta) "
                          "VALUES ('B3:ABCD3', 'BR_ABCD', 'ABCD3', 'dividendo', ?, 1, ?, 'PAGO', ?, ?, ?)", (pag, valor, st, chave, db.agora_iso()))
        self.apurar = mock.patch.object(imposto, "apurar", lambda ano=None, **k: DARF if ano == 2026 else {"meses": []})
        self.apurar.start()

    def tearDown(self):
        self.apurar.stop()
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        self.dir.cleanup()

    def titulos(self):
        with db.conectar(self.db) as c:
            return sorted(r["titulo"] for r in c.execute("SELECT titulo FROM alertas_disparos"))

    def test_avisa_o_que_importa_uma_vez_so(self):
        self.assertEqual(alertas._avisos_carteira(None, self.db, AGORA), 3)
        self.assertEqual(self.titulos(), ["CDB X vence em 16 dias", "DARF vence em 27/03", "Provento de ABCD3 caiu"])
        self.assertEqual(alertas._avisos_carteira(None, self.db, AGORA), 0)

    def test_regra_com_email_entra_na_fila_de_envio(self):
        r = alertas.criar_regra_alerta("avisos_carteira", canal="app+smtp", destino="eu@exemplo.com", db_path=self.db)
        self.assertTrue(r["ok"], r)
        alertas._avisos_carteira(r["id"], self.db, AGORA)
        with db.conectar(self.db) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM alertas_fila_envio WHERE canal = 'smtp'").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()
