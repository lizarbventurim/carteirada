"""FII tem de entrar na carteira como FII mesmo quando o catálogo da B3 ainda não foi coletado, e o banco que já gravou
FII como Ação é consertado uma vez."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import bolsa_historica as bh  # noqa: E402
import db  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": str(Path(pasta.name) / "t.db"),
                                           "CARTEIRADA_BOLSA_DB_PATH": str(Path(pasta.name) / "b.db"),
                                           "CARTEIRADA_CACHE_VIVO_DIR": str(Path(pasta.name) / "vivo")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(popular_exemplos=False)
        rede_fora = mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede no teste"))
        rede_fora.start()
        self.addCleanup(rede_fora.stop)

    def catalogo(self, tk, classe):
        with db.conectar() as c:
            c.execute("INSERT OR REPLACE INTO mercado_ativos (ticker, classe, nome_comercial, setor, primeira_coleta_em, atualizado_em) "
                      "VALUES (?, ?, ?, 'Geral', '2025-01-01', '2025-01-01')", (tk, classe, tk))

    def b3(self, tk, codbdi, espec="CI"):
        with bh.conectar() as c:
            c.execute("INSERT INTO ativo_b3 (ticker, nome, especificacao, codbdi, isin, primeiro_pregao, ultimo_pregao) "
                      "VALUES (?, ?, ?, ?, '', 20190101, 20250101)", (tk, "FII " + tk[:4] if codbdi == "12" else tk, espec, codbdi))

    def ativo(self, tk, classe):
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) "
                      "VALUES (?, ?, ?, 'Geral', 10, 10.0, 0, ?)", (tk, tk, classe, db.agora_iso()))

    def classes(self):
        with db.conectar() as c:
            return dict(c.execute("SELECT ticker, classe FROM ativos").fetchall())

    def comprar(self, *tickers):
        with db.conectar() as c:
            for tk in tickers:
                c.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, moeda, observacao, "
                          "criado_em) VALUES (?, '2025-03-10', 'compra', 10, 10, 100, 'BRL', '', '2025-03-10')", (tk,))


class TestEntradaSemCatalogo(Base):
    def test_fii_do_registro_curado_e_fii(self):
        from identidade import identificar_ativo
        self.assertEqual(identificar_ativo("MXRF11")["classe"], "fii")
        self.assertEqual(identificar_ativo("PETR4")["classe"], "acao_br")

    def test_montar_carteira_do_extrato_antes_do_catalogo(self):
        self.b3("ZZZZ11", "12")          # FII que só o histórico da B3 conhece
        self.b3("PETR4", "02", "PN")
        self.comprar("MXRF11", "ZZZZ11", "PETR4")
        import extrato_b3
        extrato_b3.montar_carteira_do_livro()
        self.assertEqual(self.classes(), {"MXRF11": "fii", "ZZZZ11": "fii", "PETR4": "acao_br"})

    def test_lancamento_manual_antes_do_catalogo(self):
        self.b3("ZZZZ11", "12")
        import lancamentos
        with db.conectar() as c:
            self.assertEqual(lancamentos._classificar(c, "MXRF11")[1], "fii")
            self.assertEqual(lancamentos._classificar(c, "ZZZZ11")[1], "fii")


class TestConsertoDoQueJaFoiGravado(Base):
    def test_fii_gravado_como_acao_vira_fii_uma_vez(self):
        from classes_carteira import reclassificar_fiis
        self.ativo("MXRF11", "acao_br")
        self.ativo("PETR4", "acao_br")
        self.ativo("ITUB4", "acao_br")
        with db.conectar() as c:
            c.execute("DELETE FROM config WHERE chave = 'fii_classe_corrigida'")
        self.assertEqual(reclassificar_fiis(), 0)     # sem catálogo ainda: não marca como feito
        self.catalogo("MXRF11", "fii")
        self.catalogo("PETR4", "acao_br")
        self.catalogo("ITUB4", "fiagro")              # o catálogo erra; o histórico da B3 diz que é ação
        self.b3("ITUB4", "02", "PN")
        self.assertEqual(reclassificar_fiis(), 1)
        self.assertEqual(self.classes(), {"MXRF11": "fii", "PETR4": "acao_br", "ITUB4": "acao_br"})
        with db.conectar() as c:
            c.execute("UPDATE ativos SET classe = 'acao_br' WHERE ticker = 'MXRF11'")   # a pessoa quis assim
        self.assertEqual(reclassificar_fiis(), 0)
        self.assertEqual(self.classes()["MXRF11"], "acao_br")

    def test_abrir_o_banco_conserta(self):
        self.ativo("MXRF11", "acao_br")
        self.catalogo("MXRF11", "fii")
        with db.conectar() as c:
            c.execute("DELETE FROM config WHERE chave = 'fii_classe_corrigida'")
        db.init_db(popular_exemplos=False)
        self.assertEqual(self.classes()["MXRF11"], "fii")

    def test_imposto_sem_catalogo_nem_historico_depende_da_classe(self):
        """Com catálogo ou histórico a classe da carteira não pesa; sem os dois, só 'fii' dá os 20% do FII."""
        import imposto
        self.ativo("ZZZZ11", "acao_br")
        self.assertEqual(imposto.classificar("ZZZZ11")["categoria"], "comum")
        with db.conectar() as c:
            c.execute("UPDATE ativos SET classe = 'fii'")
        self.assertEqual(imposto.classificar("ZZZZ11")["categoria"], "fii")
        self.b3("MXRF11", "12")
        self.ativo("MXRF11", "acao_br")
        self.assertEqual(imposto.classificar("MXRF11")["categoria"], "fii")


if __name__ == "__main__":
    unittest.main()
