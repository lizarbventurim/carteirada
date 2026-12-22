"""Três formatos do extrato de Movimentação da B3 que montavam posição errada: empréstimo de ações (não é venda),
grupamento (a linha traz a quantidade nova, às vezes com desdobro no mesmo dia) e troca de código, que chega só com o
crédito de "Atualização" no código novo, trazendo a posição inteira."""
import sys
import unittest
from pathlib import Path

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src"), str(raiz / "tests")]

import imposto  # noqa: E402
from test_regras_do_investidor import Investidor  # noqa: E402


def liq(dia, sentido, tk, q, preco="-"):
    return f"{sentido};{dia};Transferência - Liquidação;{tk} - EMPRESA;C;{q};{preco};-\n"


def linha(dia, sentido, mov, tk, q):
    return f"{sentido};{dia};{mov};{tk} - EMPRESA;C;{q};-;-\n"


class Posicao(Investidor):
    def pos(self, tk):
        p = imposto.posicao_em(imposto.processar(imposto._movimentos_completos())["posicoes"], "2025-12-31")
        return p.get(tk, {"qtd": 0.0, "custo": 0.0})

    def assertPosicao(self, tk, qtd, custo):
        p = self.pos(tk)
        self.assertAlmostEqual(p["qtd"], qtd, places=4)
        self.assertAlmostEqual(p["custo"], custo, places=2)

    def duas_vezes(self, texto):
        """Importa duas vezes e confere que a segunda não grava nada."""
        r = self.importar_mov(texto)
        self.assertEqual(self.importar_mov(texto)["importadas"], 0)
        return r


class TestEmprestimo(Posicao):
    def emprestimo(self, dia):
        return (linha(dia, "Credito", "Empréstimo", "AAAA4", 15) + linha(dia, "Debito", "Transferência", "AAAA4", 15)
                + liq(dia, "Debito", "AAAA4", 15) + linha(dia, "Credito", "Transferência", "AAAA4", 15))

    def test_papel_emprestado_continua_na_posicao(self):
        self.duas_vezes(liq("06/03/2025", "Credito", "AAAA4", 15, "10,00") + self.emprestimo("22/09/2025"))
        self.assertPosicao("AAAA4", 15, 150)
        self.assertEqual(self.vendas("AAAA4"), [])

    def test_retorno_do_emprestimo_nao_vira_compra(self):
        # na volta a B3 manda só a linha "Empréstimo" e, no pregão seguinte, a liquidação do papel, às vezes com preço
        for preco in ("-", "4,75"):
            with self.subTest(preco=preco):
                self.setUp()
                self.duas_vezes(liq("06/03/2025", "Credito", "AAAA4", 15, "10,00") + self.emprestimo("22/09/2025")
                                + linha("07/10/2025", "Credito", "Empréstimo", "AAAA4", 15) + liq("08/10/2025", "Credito", "AAAA4", 15, preco))
                self.assertPosicao("AAAA4", 15, 150)

    def test_compra_na_semana_do_emprestimo_continua_compra(self):
        self.duas_vezes(liq("06/03/2025", "Credito", "AAAA4", 15, "10,00") + self.emprestimo("22/09/2025")
                        + liq("23/09/2025", "Credito", "AAAA4", 15, "12,00"))
        self.assertPosicao("AAAA4", 30, 330)

    def test_venda_com_preco_no_dia_do_emprestimo_continua_venda(self):
        self.duas_vezes(liq("06/03/2025", "Credito", "AAAA4", 30, "10,00") + self.emprestimo("22/09/2025")
                        + liq("22/09/2025", "Debito", "AAAA4", 15, "12,00"))
        self.assertPosicao("AAAA4", 15, 150)
        self.assertEqual(self.vendas("AAAA4")[0]["resultado"], 30.0)


class TestGrupamento(Posicao):
    def test_grupamento_simples_traz_a_quantidade_nova(self):
        r = self.duas_vezes(liq("06/03/2025", "Credito", "BBBB3", 11, "3,00") + linha("26/06/2025", "Credito", "Grupamento", "BBBB3", "0,37"))
        self.assertEqual(r["problemas"], [])
        self.assertPosicao("BBBB3", 0.37, 33)

    def test_grupamento_com_fracao_e_desdobro_no_mesmo_dia(self):
        r = self.duas_vezes(liq("06/03/2025", "Credito", "CCCC3", 293, "1,00")
                            + linha("06/06/2025", "Credito", "Desdobro", "CCCC3", 18)
                            + linha("06/06/2025", "Debito", "Fração em Ativos", "CCCC3", "0,93")
                            + linha("06/06/2025", "Credito", "Grupamento", "CCCC3", "2,93")
                            + "Credito;30/06/2025;Leilão de Fração;CCCC3 - EMPRESA;C;0,93;110,00;102,30\n")
        self.assertEqual(r["problemas"], [])
        # a fração é 0,93 de 2,93 ações agrupadas: leva a mesma parte do custo; o resto (2 → 20) fica com o que sobra
        self.assertPosicao("CCCC3", 20, 293 * 2 / 2.93)
        self.assertEqual(self.vendas("CCCC3")[0]["custo"], round(293 * 0.93 / 2.93, 2))


    def test_reimportar_dois_eventos_do_mesmo_papel_nao_aplica_o_primeiro_duas_vezes(self):
        self.duas_vezes(liq("06/03/2025", "Credito", "DDDD3", 100, "3,00") + linha("14/04/2025", "Credito", "Desdobro", "DDDD3", 50)
                        + linha("26/06/2025", "Credito", "Grupamento", "DDDD3", "1,5"))
        self.assertPosicao("DDDD3", 1.5, 300)


class TestTrocaDeCodigo(Posicao):
    COMPRA = liq("06/03/2025", "Credito", "VVAR3", 10, "10,00")
    PARA_VIIA = linha("17/03/2025", "Credito", "Atualização", "VIIA3", 10)
    DEPOIS = liq("08/04/2025", "Credito", "VIIA3", 5, "4,00")
    PARA_BHIA = linha("21/05/2025", "Credito", "Atualização", "BHIA3", 15)
    VENDA = liq("03/06/2025", "Debito", "BHIA3", 15, "2,00")

    def confere(self):
        for tk in ("VVAR3", "VIIA3", "BHIA3"):
            self.assertPosicao(tk, 0, 0)
        self.assertEqual(self.vendas("BHIA3")[0]["custo"], 120.0)

    def test_duas_trocas_seguidas_no_mesmo_arquivo(self):
        self.duas_vezes(self.COMPRA + self.PARA_VIIA + self.DEPOIS + self.PARA_BHIA + self.VENDA)
        self.confere()

    def test_um_arquivo_por_periodo(self):
        for parte in (self.COMPRA, self.PARA_VIIA + self.DEPOIS, self.PARA_BHIA + self.VENDA):
            self.duas_vezes(parte)
        self.confere()

    def test_atualizacao_que_so_confirma_a_posicao_nao_muda_nada(self):
        self.duas_vezes(self.COMPRA + self.PARA_VIIA + linha("10/04/2025", "Credito", "Atualização", "VIIA3", 10))
        self.assertPosicao("VIIA3", 10, 100)

    def test_quantidade_que_nao_bate_avisa_e_nao_converte(self):
        r = self.duas_vezes(self.COMPRA + linha("17/03/2025", "Credito", "Atualização", "VIIA3", 7))
        self.assertPosicao("VVAR3", 10, 100)
        self.assertPosicao("VIIA3", 0, 0)
        self.assertTrue(any("VIIA3" in p for p in r["problemas"]))


if __name__ == "__main__":
    unittest.main()
