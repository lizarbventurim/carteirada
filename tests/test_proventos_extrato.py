"""Proventos recebidos têm de bater com a B3: o que o extrato de Movimentação diz que caiu na conta é o que a aba
Proventos soma. Cada teste é uma diferença vista numa importação real (com dados inventados aqui)."""
import sqlite3
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_regras_do_investidor import Investidor, bh, db  # noqa: E402  (ajusta o sys.path para src/)

import dividendos  # noqa: E402

ANO = date.today().year - 1   # ano fechado: os testes valem em qualquer dia


def br(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def linha(dia, mov, tk, qtd, unit, valor):
    n = lambda v: f"{v}".replace(".", ",")  # noqa: E731
    return f"Credito;{br(dia)};{mov};{tk} - NOME;C;{n(qtd)};{n(unit)};{n(valor)}\n"


class Proventos(Investidor):
    def setUp(self):
        super().setUp()
        dividendos._LIVRO_MEMO.clear()

    def carteira(self, tk, qtd, classe="acao_br"):
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, quantidade, preco_medio, criado_em) VALUES (?, ?, ?, ?, 10, ?)",
                      (tk, tk, classe, qtd, db.agora_iso()))
        dividendos.registrar_movimentacao(tk, f"{ANO - 2}-01-10", "compra", qtd, 10.0)

    def provento(self, tk, tipo, valor, pagamento, data_com=None, fonte="Fundamentus", status="PAGO"):
        com = data_com or (date.fromisoformat(pagamento) - timedelta(days=15)).isoformat()
        return dividendos.registrar_provento(tk, tipo, valor, data_com=com, data_pagamento=pagamento, status=status, fonte=fonte)

    def recebido(self):
        return dividendos.dashboard_dividendos()["indicadores"]["acumulados"]

    def por_ano(self):
        return {s["periodo"]: s["valor"] for s in dividendos.dashboard_dividendos()["series"]["anual"]}


class TestValorDoExtratoNoFII(Proventos):
    def test_rendimento_do_extrato_vale_para_evento_de_fii_e_fiagro(self):
        for tk, tipo in (("MXRF11", "rendimento_fii"), ("VGIA11", "rendimento_fiagro")):
            self.carteira(tk, 65, "fii")
            self.provento(tk, tipo, 0.10, f"{ANO}-03-14")
            self.importar_mov(linha(f"{ANO}-03-14", "Rendimento", tk, 65, 0.095, 6.17))
            with db.conectar() as c:
                r = c.execute("SELECT valor_liquido, evidencia_pagamento FROM proventos WHERE ticker = ?", (tk,)).fetchone()
            self.assertEqual((r[0], r[1]), (6.17, "Extrato de Movimentação da B3"), tk)
        self.assertAlmostEqual(self.recebido(), 12.34)


class TestDashboardUsaOValorConfirmado(Proventos):
    def test_quantidade_do_livro_diferente_nao_muda_o_que_caiu(self):
        self.carteira("MXRF11", 60, "fii")   # o livro tem menos cotas do que a B3 pagou
        self.provento("MXRF11", "rendimento_fii", 0.10, f"{ANO}-03-14")
        self.importar_mov(linha(f"{ANO}-03-14", "Rendimento", "MXRF11", 65, 0.095, 6.17))
        self.assertAlmostEqual(self.recebido(), 6.17)


class TestCreditoSoNoExtrato(Proventos):
    def test_credito_sem_evento_publicado_entra_nos_recebidos(self):
        self.carteira("CPTS11", 44, "fii")
        self.importar_mov(linha(f"{ANO}-04-20", "Rendimento", "CPTS11", 44, 0.09, 3.96))
        painel = dividendos.dashboard_dividendos()
        self.assertAlmostEqual(painel["indicadores"]["acumulados"], 3.96)
        self.assertEqual(painel["participacao"]["por_empresa"], [{"chave": "CPTS11", "valor": 3.96}])


class TestEventoDuplicado(Proventos):
    def test_evento_que_o_extrato_nao_tem_nao_conta(self):
        self.carteira("PETR4", 100)
        self.provento("PETR4", "dividendo", 1.0, f"{ANO}-06-20", data_com=f"{ANO}-05-30")
        self.provento("PETR4", "dividendo", 1.0, f"{ANO}-06-20", data_com=f"{ANO}-05-28")
        self.importar_mov(linha(f"{ANO}-01-05", "Dividendo", "VALE3", 1, 1.0, 1.0)
                          + linha(f"{ANO}-06-20", "Dividendo", "PETR4", 100, 1.0, 100.0)
                          + linha(f"{ANO}-11-05", "Dividendo", "VALE3", 1, 1.0, 1.0))
        self.assertAlmostEqual(self.recebido(), 102.0)

    def test_dois_dividendos_de_verdade_no_mesmo_dia_ficam_os_dois(self):
        self.carteira("PETR4", 100)
        self.provento("PETR4", "dividendo", 1.0, f"{ANO}-06-20", data_com=f"{ANO}-05-30")
        self.provento("PETR4", "dividendo", 0.5, f"{ANO}-06-20", data_com=f"{ANO}-05-28")
        self.importar_mov(linha(f"{ANO}-06-20", "Dividendo", "PETR4", 100, 1.0, 100.0)
                          + linha(f"{ANO}-06-20", "Dividendo", "PETR4", 100, 0.5, 50.0))
        self.assertAlmostEqual(self.recebido(), 150.0)
        with db.conectar() as c:
            valores = sorted(r[0] for r in c.execute("SELECT valor_liquido FROM proventos WHERE ticker = 'PETR4'"))
        self.assertEqual(valores, [50.0, 100.0])

    def test_evento_fora_do_periodo_do_extrato_continua_contando(self):
        self.carteira("PETR4", 100)
        self.provento("PETR4", "dividendo", 1.0, f"{ANO - 1}-06-20")
        self.importar_mov(linha(f"{ANO}-06-20", "Dividendo", "PETR4", 100, 1.0, 100.0))
        self.assertEqual(self.por_ano(), {str(ANO - 1): 100.0, str(ANO): 100.0})


class TestLinhasIdenticas(Proventos):
    ARQUIVO = (linha(f"{ANO}-02-10", "Rendimento", "SNCI11", 1, 0.52, 0.52) * 2
               + linha(f"{ANO}-03-10", "Rendimento", "SNCI11", 1, 1.19, 1.19))

    def soma(self):
        with db.conectar() as c:
            return round(c.execute("SELECT SUM(valor) FROM proventos_extrato").fetchone()[0], 2)

    def test_duas_linhas_iguais_contam_duas_vezes_e_reimportar_nao_duplica(self):
        self.assertEqual(self.importar_mov(self.ARQUIVO)["proventos_do_extrato"], 3)
        self.assertEqual(self.soma(), 2.23)
        self.assertEqual(self.importar_mov(self.ARQUIVO)["proventos_do_extrato"], 0)
        self.assertEqual(self.soma(), 2.23)

    def test_banco_antigo_guarda_o_que_tinha_e_recupera_a_linha_na_reimportacao(self):
        with sqlite3.connect(self.p) as c:
            c.execute("DROP TABLE proventos_extrato")
            c.execute("CREATE TABLE proventos_extrato (ticker TEXT NOT NULL, data TEXT NOT NULL, tipo TEXT NOT NULL, quantidade REAL DEFAULT 0, "
                      "valor_unitario REAL DEFAULT 0, valor REAL NOT NULL, instituicao TEXT DEFAULT '', importado_em TEXT NOT NULL, "
                      "PRIMARY KEY (ticker, data, tipo, instituicao, quantidade, valor))")
            c.execute("INSERT INTO proventos_extrato VALUES ('SNCI11', ?, 'rendimento', 1, 0.52, 0.52, 'C', 'antes')", (f"{ANO}-02-10",))
        db.init_db(db_path=self.p, popular_exemplos=False)
        self.assertEqual(self.soma(), 0.52)
        self.importar_mov(self.ARQUIVO)
        self.assertEqual(self.soma(), 2.23)


class TestTotalDoAno(Proventos):
    def test_total_do_ano_e_a_soma_do_extrato(self):
        self.carteira("MXRF11", 65, "fii")
        self.carteira("PETR4", 100)
        self.provento("MXRF11", "rendimento_fii", 0.10, f"{ANO}-03-14")
        self.provento("PETR4", "jcp", 1.0, f"{ANO}-05-20")
        self.provento("PETR4", "dividendo", 2.0, f"{ANO}-06-20")   # a B3 não pagou
        self.importar_mov(linha(f"{ANO}-01-05", "Dividendo", "VALE3", 3, 0.5, 1.5)   # papel fora da carteira e do livro
                          + linha(f"{ANO}-03-14", "Rendimento", "MXRF11", 65, 0.095, 6.17)
                          + linha(f"{ANO}-05-20", "Juros Sobre Capital Próprio", "PETR4", 100, 1.0, 85.0)
                          + linha(f"{ANO}-12-10", "Rendimento", "MXRF11", 65, 0.095, 6.17))
        self.assertEqual(self.por_ano(), {str(ANO): 98.84})


class TestAReceber(Proventos):
    def test_anunciado_de_anos_atras_sai_e_o_futuro_fica(self):
        self.carteira("PETR4", 100)
        self.carteira("MXRF11", 65, "fii")
        hoje = date.today()
        dividendos.registrar_provento("PETR4", "jcp", 0.1, data_ex="2019-12-02", fonte="Yahoo")
        self.provento("PETR4", "jcp", 0.1, "2021-03-18", status="PAGAMENTO_ANUNCIADO")
        self.provento("MXRF11", "rendimento_fii", 0.1, (hoje + timedelta(days=10)).isoformat(),
                      data_com=(hoje - timedelta(days=3)).isoformat(), status="PAGAMENTO_ANUNCIADO")
        painel = dividendos.dashboard_dividendos()
        self.assertEqual([p["ticker"] for p in painel["proximos_pagamentos"]], ["MXRF11"])
        self.assertAlmostEqual(painel["indicadores"]["anunciados"], 6.5)

    def test_rendimento_de_fii_que_so_a_fonte_reserva_tem_aparece_a_receber(self):
        """Pagador mensal: o Fundamentus ainda não listou o mês, e o último dele está a 30 dias."""
        self.carteira("SNCI11", 10, "fii")
        hoje = date.today()
        n = lambda d: int(d.strftime("%Y%m%d"))  # noqa: E731
        ex_ant, ex_novo = hoje - timedelta(days=36), hoje - timedelta(days=6)
        self.evento("SNCI11", "rendimento", n(ex_ant), valor=1.0, data_com=n(ex_ant - timedelta(days=1)), pagamento=n(ex_ant + timedelta(days=12)))
        with bh.conectar() as c:
            c.execute("INSERT INTO evento (ticker, tipo, tipo_original, data_ex, valor, proporcao, fonte, chave) "
                      "VALUES ('SNCI11', 'rendimento', 'rendimento', ?, 1.0, '', 'yahoo_div', 'y')", (n(ex_novo),))
            c.execute("INSERT INTO ativo_b3 (ticker, nome, especificacao, codbdi, isin, primeiro_pregao, ultimo_pregao) "
                      "VALUES ('SNCI11', 'FII', 'CI', '12', '', ?, ?)", (n(hoje - timedelta(days=60)), n(hoje)))
            for i in range(60, -1, -1):
                c.execute("INSERT INTO pregao (ticker, data, fechamento) VALUES ('SNCI11', ?, 100)", (n(hoje - timedelta(days=i)),))
        dividendos.sincronizar_proventos_de_eventos()
        dividendos.sincronizar_proventos_de_eventos()   # de novo não duplica
        proximos = dividendos.dashboard_dividendos()["proximos_pagamentos"]
        self.assertEqual([(p["ticker"], p["valor_liquido_brl"]) for p in proximos], [("SNCI11", 10.0)])


if __name__ == "__main__":
    unittest.main()
