"""No macOS 27, passar null como retorno do evaluateJavaScript derruba o widget (o app aborta ao voltar da página)."""
import re
import unittest
from pathlib import Path

BARRA = (Path(__file__).resolve().parents[1] / "widget" / "mac" / "barra.js").read_text(encoding="utf-8")


class WidgetMac(unittest.TestCase):
    def test_toda_chamada_a_pagina_entrega_uma_funcao_de_retorno(self):
        chamadas = [ln.strip() for ln in BARRA.splitlines() if ".evaluateJavaScriptCompletionHandler(" in ln]
        self.assertTrue(chamadas)
        sem_funcao = [c for c in chamadas if not re.search(r", SEM_RETORNO\);", c)]
        self.assertEqual(sem_funcao, [])


if __name__ == "__main__":
    unittest.main()


class PlanejamentoNoWidget(unittest.TestCase):
    def setUp(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "widget"))
        import controle
        self.f = controle._planejamento

    def test_sem_nada_nao_aparece(self):
        self.assertEqual(self.f({}), {"mes": None, "renda_fixa": None, "objetivo": None, "vencimento": None})

    def test_objetivo_em_aberto_de_prazo_mais_perto_e_o_principal(self):
        def o(nome, falta, prazo=""):
            return {"nome": nome, "atual": 10, "meta": 100, "pct": 10, "falta": falta, "por_mes": None, "prazo": prazo}
        nomes = lambda lista: self.f({"objetivos": lista})["objetivo"]["nome"]
        self.assertEqual(nomes([o("feito", 0, "2027-01-01"), o("sem prazo", 90), o("longe", 90, "2030-01-01"), o("perto", 90, "2027-06-01")]), "perto")
        self.assertEqual(nomes([o("feito", 0)]), "feito")

    def test_vencimento_so_quando_esta_perto(self):
        def v(nome, situacao):
            return {"nome": nome, "ticker": nome, "valor": 1, "vencimento": "2027-01-15", "dias": 24, "situacao": situacao}
        r = self.f({"vencimentos": {"com_data": [v("a", "perto"), v("b", "longe")]}})["vencimento"]
        self.assertEqual((r["nome"], r["mais"]), ("a", 0))
        self.assertIsNone(self.f({"vencimentos": {"com_data": [v("b", "longe")]}})["vencimento"])

    def test_tocar_no_bloco_abre_o_planejamento(self):
        import controle
        self.assertIn("planejamento", controle.ABAS)
