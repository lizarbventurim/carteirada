"""Extrato de Custódia do Nubank (PDF): entram as caixinhas; o que é bolsa já vem do extrato da B3 e só é conferido.
O PDF daqui é inventado, montado do mesmo jeito que o do Nubank (um bloco de texto por célula, fontes com mapa próprio)."""
import base64
import os
import sys
import tempfile
import unittest
import zlib
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import db  # noqa: E402
import dividendos  # noqa: E402
import extrato_nubank  # noqa: E402
import lancamentos  # noqa: E402
import lobos  # noqa: E402


def br(v):
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pdf(linhas):
    """Cada linha é uma lista de células. As linhas pares usam uma fonte e as ímpares outra, com códigos diferentes para
    a mesma letra (como no PDF de verdade): decodificar com o mapa errado dá lixo."""
    letras = sorted({ch for ln in linhas for cel in ln for ch in cel})
    mapas = [{ch: 3 + i for i, ch in enumerate(letras)}, {ch: 3 + i for i, ch in enumerate(reversed(letras))}]
    conteudo = []
    for i, ln in enumerate(linhas):
        for j, cel in enumerate(ln):
            cod = "".join(f"{mapas[i % 2][ch]:04X}" for ch in cel)
            conteudo.append(f"BT\n/F{i % 2 + 1} 10 Tf\n1 0 0 1 {24 + 110 * j}.5 {560 - 14 * i}.25 Tm\n<{cod}> Tj\nET")

    def fluxo(n, texto):
        z = zlib.compress(texto.encode())
        return b"%d 0 obj\n<< /Length %d\n/Filter /FlateDecode >>\nstream\r\n" % (n, len(z)) + z + b"\nendstream\nendobj\n"

    saida = b"%PDF-1.4\n1 0 obj\n<< /Type /Page /Contents 3 0 R /Resources 2 0 R >>\nendobj\n"
    saida += b"2 0 obj\n<< /Font 8 0 R >>\nendobj\n8 0 obj\n<< /F1 4 0 R /F2 6 0 R >>\nendobj\n" + fluxo(3, "\n".join(conteudo))
    for k, (fonte, cmap) in enumerate(((4, 5), (6, 7))):
        saida += b"%d 0 obj\n<< /Type /Font /Subtype /Type0 /ToUnicode %d 0 R >>\nendobj\n" % (fonte, cmap)
        chars = "\n".join(f"<{c:04X}> <{ord(ch):04X}>" for ch, c in mapas[k].items())
        saida += fluxo(cmap, f"begincmap\n{len(letras)} beginbfchar\n{chars}\nendbfchar\nendcmap")
    return saida + b"%%EOF"


def extrato(dia, caixinhas, bolsa=(), total_caixinhas=None):
    """caixinhas: [(nome, saldo bruto)]; bolsa: [(ticker, quantidade, valor)]."""
    soma = sum(v for _, v in caixinhas) if total_caixinhas is None else total_caixinhas
    soma_b = sum(v for _, _, v in bolsa)
    linhas = [["Extrato de Custódia", f"Custódia em: {dia:%d/%m/%Y}"], ["CPF", "000.000.000-00"], ["Resumo da posição consolidada"],
              ["Caixinhas", br(soma), "0,00", "0,00", br(soma)], ["Bolsa de Valores", br(soma_b), "0,00", "0,00", br(soma_b)],
              ["Total geral", br(soma + soma_b), "0,00", "0,00", br(soma + soma_b)], ["Custódia em Caixinhas"]]
    for nome, v in caixinhas:
        linhas += [[f'Caixinha "{nome}"'], ["Tipo de Ativo", "Emissor", "Saldo Bruto (R$)"],
                   ["RDB Resgate Imediato", "Nubank", br(v), "0,00", "0,00", br(v), "No mesmo dia"], ["Total", br(v), "0,00", "0,00", br(v)]]
    linhas.append(["Custódia em Bolsa de Valores"])
    for tk, q, v in bolsa:
        linhas.append(["Ação brasileira", f"Empresa ({tk})", br(q), br(v), "Até 2 dias úteis"])
    return pdf(linhas)


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": str(Path(pasta.name) / "t.db"),
                                           "CARTEIRADA_BOLSA_DB_PATH": str(Path(pasta.name) / "bolsa.db"),
                                           "CARTEIRADA_CACHE_VIVO_DIR": str(Path(pasta.name) / "vivo")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(popular_exemplos=False)
        dividendos._LIVRO_MEMO.clear()
        rede = mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede no teste"))
        rede.start()
        self.addCleanup(rede.stop)
        self.hoje = date.today()

    def ativos(self):
        with db.conectar() as c:
            return [dict(r) for r in c.execute("SELECT * FROM ativos ORDER BY ticker")]

    def item(self, tk):
        return [i for i in lobos.consolidar_carteira()["itens"] if i["ticker"] == tk][0]

    def importar(self, dados, **kw):
        return extrato_nubank.importar_extrato_nubank(dados, confirmar=True, **kw)


TK = "NU RDB RESERVA DE EMERGENCIA"


class TestLeitura(Base):
    def test_le_a_data_as_caixinhas_e_a_bolsa(self):
        r = extrato_nubank.ler(extrato(date(2026, 3, 9), [("Reserva de Emergência", 1645.84)], [("BBSE3", 2, 72.0)]))
        self.assertEqual(r["data"], "2026-03-09")
        self.assertEqual([(c["nome"], c["tipo"], c["bruto"]) for c in r["caixinhas"]], [("Reserva de Emergência", "RDB", 1645.84)])
        self.assertEqual(r["bolsa"], [{"ticker": "BBSE3", "quantidade": 2.0, "valor": 72.0}])
        self.assertNotIn("000.000.000-00", repr(r))
        self.assertEqual(r["nao_importado"], [])

    def test_soma_que_nao_fecha_ou_arquivo_que_nao_e_o_extrato_e_recusado(self):
        r = self.importar(extrato(self.hoje, [("Viagem", 100.0)], total_caixinhas=150.0))
        self.assertFalse(r["ok"])
        self.assertFalse(self.importar(pdf([["Outro documento"]]))["ok"])
        self.assertFalse(self.importar(b"isto nao e um pdf")["ok"])
        self.assertEqual(self.ativos(), [])


class TestImportacao(Base):
    def test_banco_que_ja_existia_ganha_as_colunas_ao_abrir(self):
        with db.conectar() as c:
            for col in ("saldo_informado", "saldo_data", "saldo_ate_mov"):
                c.execute(f"ALTER TABLE ativos DROP COLUMN {col}")
        db.init_db(popular_exemplos=False)
        self.assertTrue(self.importar(extrato(self.hoje, [("Viagem", 10.0)]))["ok"])

    def test_previa_nao_grava_e_confirmar_cria_a_caixinha(self):
        dados = extrato(self.hoje, [("Reserva de Emergência", 645.84)])
        previa = extrato_nubank.importar_extrato_nubank(dados)
        self.assertEqual([(c["ticker"], c["situacao"], c["saldo"]) for c in previa["caixinhas"]], [(TK, "nova", 645.84)])
        self.assertEqual(self.ativos(), [])
        self.assertTrue(self.importar(dados)["ok"])
        a = self.ativos()[0]
        self.assertEqual((a["ticker"], a["classe"], a["indexador"], a["taxa_anual"], a["saldo_informado"], a["saldo_data"]),
                         (TK, "renda_fixa", "CDI", 100.0, 645.84, self.hoje.isoformat()))
        self.assertAlmostEqual(self.item(TK)["valor_atual"], 645.84, places=2)

    def test_valor_aplicado_informado_vira_o_custo_e_o_saldo_vale_como_esta(self):
        self.importar(extrato(self.hoje, [("Reserva de Emergência", 645.84)]), aplicados={TK: "600,00"})
        it = self.item(TK)
        self.assertAlmostEqual(it["investido"], 600.0)
        self.assertAlmostEqual(it["valor_atual"], 645.84, places=2)

    def test_saldo_rende_a_partir_da_data_do_extrato(self):
        self.importar(extrato(self.hoje - timedelta(days=60), [("Reserva de Emergência", 1000.0)]))
        self.assertGreater(self.item(TK)["valor_atual"], 1005.0)

    def test_reimportar_atualiza_o_saldo_mantem_o_custo_e_extrato_antigo_nao_volta(self):
        antigo = extrato(self.hoje - timedelta(days=30), [("Reserva de Emergência", 600.0)])
        self.importar(antigo)
        self.importar(extrato(self.hoje, [("Reserva de Emergência", 900.0)]))
        self.assertEqual(len(self.ativos()), 1)
        self.assertAlmostEqual(self.item(TK)["investido"], 600.0)
        self.assertAlmostEqual(self.item(TK)["valor_atual"], 900.0, places=2)
        r = self.importar(antigo)
        self.assertEqual(r["caixinhas"][0]["situacao"], "extrato antigo")
        self.assertAlmostEqual(self.item(TK)["valor_atual"], 900.0, places=2)

    def test_aplicacao_depois_do_extrato_soma_ao_saldo(self):
        self.importar(extrato(self.hoje - timedelta(days=10), [("Reserva de Emergência", 1000.0)]))
        antes = self.item(TK)["valor_atual"]
        lancamentos.movimentar_renda_fixa(self.ativos()[0]["id"], "aporte", 500, self.hoje.isoformat())
        self.assertAlmostEqual(self.item(TK)["valor_atual"], antes + 500, places=2)
        self.assertAlmostEqual(self.item(TK)["investido"], 1500.0)

    def test_aplicacao_lancada_no_dia_do_extrato_depois_de_importar_tambem_soma(self):
        self.importar(extrato(self.hoje, [("Reserva de Emergência", 1000.0)]))
        lancamentos.movimentar_renda_fixa(self.ativos()[0]["id"], "aporte", 500, self.hoje.isoformat())
        self.assertAlmostEqual(self.item(TK)["valor_atual"], 1500.0, places=2)
        self.importar(extrato(self.hoje, [("Reserva de Emergência", 1500.0)]))   # o extrato novo já traz os 500
        self.assertAlmostEqual(self.item(TK)["valor_atual"], 1500.0, places=2)
        self.assertAlmostEqual(self.item(TK)["investido"], 1500.0)

    def test_caixinha_que_sumiu_e_avisada_e_nao_apagada(self):
        self.importar(extrato(self.hoje - timedelta(days=1), [("Viagem", 100.0), ("Reserva de Emergência", 200.0)]))
        r = self.importar(extrato(self.hoje, [("Reserva de Emergência", 200.0)]))
        self.assertEqual(r["sumidas"], ["NU RDB VIAGEM"])
        self.assertEqual(len(self.ativos()), 2)


class TestBolsaSoConfere(Base):
    def test_acao_do_pdf_nao_cria_posicao_nem_compra(self):
        with db.conectar() as c:
            c.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, moeda, criado_em, instituicao) "
                      "VALUES ('BBSE3', '2026-01-05', 'compra', 2, 30, 60, 'BRL', 'x', 'NU INVESTIMENTOS S.A. - CTVM')")
        r = self.importar(extrato(self.hoje, [], [("BBSE3", 2, 72.0), ("MXRF11", 3, 25.0)]))
        self.assertEqual([(b["ticker"], b["situacao"], b["no_livro"]) for b in r["bolsa"]],
                         [("BBSE3", "confere", 2.0), ("MXRF11", "fora do livro", 0.0)])
        self.assertEqual(self.ativos(), [])
        with db.conectar() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM movimentacoes").fetchone()[0], 1)


class TestEnvioPeloApp(Base):
    def test_arquivo_em_base64_como_a_tela_manda(self):
        b64 = "data:application/pdf;base64," + base64.b64encode(extrato(self.hoje, [("Viagem", 10.0)])).decode()
        r = extrato_nubank.importar_extrato_nubank_base64(b64)
        self.assertEqual((r["ok"], r["gravado"], r["caixinhas"][0]["nome"]), (True, False, "Viagem"))


if __name__ == "__main__":
    unittest.main()
