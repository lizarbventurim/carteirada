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


