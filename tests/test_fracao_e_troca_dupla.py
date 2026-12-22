"""Fração que a B3 informa como quantidade 0 (a quantidade sai do leilão) e duas trocas de código no mesmo dia."""
import sys
import unittest
from pathlib import Path

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src"), str(raiz / "tests")]

import extrato_b3  # noqa: E402
import imposto  # noqa: E402

CAB = "Entrada/Saída;Data;Movimentação;Produto;Instituição;Quantidade;Preço unitário;Valor da Operação\n"


def mov(i, dia, tk, tipo, q, preco=0.0):
    return {"id": i, "data": dia, "ticker": tk, "tipo": tipo, "quantidade": q, "preco_unitario": preco, "valor_total": q * preco}


class FracaoZerada(unittest.TestCase):
    def ler(self, linhas):
        r = extrato_b3.interpretar(extrato_b3.ler_csv(CAB + linhas))
        return [m for m in r["movs"] if "fração" in m["origem"]]

    def test_quantidade_vem_do_leilao(self):
        m = self.ler("Credito;30/12/2021;Leilão de Fração;LREN3 - LOJAS RENNER;C;0;25,23;2,52\n"
                     "Debito;10/12/2021;Fração em Ativos;LREN3 - LOJAS RENNER;C;0;-;-\n")
        self.assertEqual([(x["tipo"], x["quantidade"], x["preco"]) for x in m], [("venda", 0.1, 25.2)])

    def test_sem_leilao_nao_grava_venda_de_zero(self):
        self.assertEqual(self.ler("Debito;10/12/2021;Fração em Ativos;LREN3 - LOJAS RENNER;C;0;-;-\n"), [])


class TrocaDupla(unittest.TestCase):
    def test_cada_codigo_leva_o_seu_custo(self):
        dia = "2025-11-10"
        r = imposto.processar([mov(1, "2024-01-02", "ELET3", "compra", 10, 40.0), mov(2, "2024-01-02", "ELET6", "compra", 10, 20.0),
                               mov(3, dia, "ELET3", "incorporacao_saida", 10), mov(4, dia, "ELET6", "incorporacao_saida", 10),
                               mov(5, dia, "AXIA3", "incorporacao_entrada", 10), mov(6, dia, "AXIA6", "incorporacao_entrada", 10)],
                              preco_do_dia=lambda *a: None)
        p = imposto.posicao_em(r["posicoes"], "2025-12-31")
        self.assertEqual((round(p["AXIA3"]["custo"], 2), round(p["AXIA6"]["custo"], 2)), (400.0, 200.0))


if __name__ == "__main__":
    unittest.main()
