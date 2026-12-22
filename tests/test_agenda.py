"""Arquivo .ics com as datas da carteira (data com e pagamento) e os DARFs que ainda vão vencer."""
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import agenda  # noqa: E402
import db  # noqa: E402

HOJE = date(2026, 12, 22)


class TestAgenda(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        base = Path(pasta.name)
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": str(base / "t.db"),
                                           "CARTEIRADA_BOLSA_DB_PATH": str(base / "bolsa.db")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(db_path=str(base / "t.db"), popular_exemplos=False)
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, criado_em) "
                      "VALUES ('MXRF11', 'MXRF11', 'fii', 'Papel', 100, 10, ?)", (db.agora_iso(),))
        self.darfs = {}
        self.linhas = []
        p = mock.patch.object(agenda, "apurar", lambda ano, hoje=None: {"meses": self.darfs.get(ano, [])})
        p.start()
        self.addCleanup(p.stop)

    def provento(self, tk="MXRF11", com=None, pag=None, liquido=12.0, qtd=100, status="ANUNCIADO", tipo="rendimento_fii"):
        linha = {"ticker": tk, "tipo_evento": tipo, "data_com": com, "data_pagamento": pag, "valor_por_ativo": 0.12,
                 "valor_liquido": liquido, "quantidade_elegivel": qtd, "status": status}
        self.linhas.append(linha)

    def eventos(self):
        with mock.patch.object(agenda, "_proventos", return_value=self.linhas):
            return agenda.eventos(HOJE)

    def titulos(self):
        return [(e["data"].isoformat(), e["titulo"]) for e in self.eventos()]

    def test_data_com_e_pagamento_de_hoje_em_diante(self):
        self.provento(com="2026-12-22", pag="2027-01-15")
        self.provento(com="2026-11-30", pag="2026-12-15")  # já passou
        self.assertEqual(self.titulos(), [("2026-12-22", "MXRF11 · data com"),
                                          ("2027-01-15", "MXRF11 · cai na conta (R$ 12,00)")])

    def test_dois_pagamentos_no_mesmo_dia_somam_num_evento_so(self):
        self.provento(pag="2027-01-15", tipo="dividendo", liquido=1000.0)
        self.provento(pag="2027-01-15", tipo="jcp", liquido=234.5)
        self.assertEqual(self.titulos(), [("2027-01-15", "MXRF11 · cai na conta (R$ 1.234,50)")])

    def test_sem_direito_nao_anuncia_dinheiro(self):
        self.provento(com="2026-12-30", pag="2027-01-15", qtd=0, liquido=0)
        self.assertEqual(self.titulos(), [("2026-12-30", "MXRF11 · data com")])

    def test_so_darf_que_ainda_vai_vencer(self):
        self.darfs = {2026: [{"mes": "2026-10", "darf": {"valor": 50.0, "vencimento": "2026-11-30"}},
                             {"mes": "2026-11", "darf": {"valor": 148.3, "vencimento": "2026-12-31"}},
                             {"mes": "2026-12", "darf": None}]}
        self.assertEqual(self.titulos(), [("2026-12-31", "DARF de novembro vence (R$ 148,30)")])

    def test_arquivo_ics(self):
        self.provento(pag="2027-01-31")
        with mock.patch.object(agenda, "_proventos", return_value=self.linhas):
            texto = agenda.gerar_ics(HOJE)
        self.assertTrue(texto.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(texto.endswith("END:VCALENDAR\r\n"))
        for linha in ("DTSTART;VALUE=DATE:20270131", "DTEND;VALUE=DATE:20270201",
                      "UID:pagamento-MXRF11-20270131@carteirada", "SUMMARY:MXRF11 · cai na conta (R$ 12\\,00)"):
            self.assertIn(linha + "\r\n", texto)
        self.assertTrue(all(len(l.encode()) <= 75 for l in texto.split("\r\n")))

    def test_sem_nada_pela_frente_nao_gera_arquivo(self):
        with mock.patch.object(agenda, "_proventos", return_value=[]):
            self.assertEqual(agenda.gerar_ics(HOJE), "")


if __name__ == "__main__":
    unittest.main()
