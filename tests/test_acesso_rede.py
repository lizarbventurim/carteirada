"""Acesso de outro aparelho da rede: sem senha ninguém entra; neste computador nada muda."""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import acesso_rede  # noqa: E402
import app  # noqa: E402
import db  # noqa: E402


class Porta(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": os.path.join(d.name, "t.db")})
        p.start()
        self.addCleanup(p.stop)
        db.init_db()
        acesso_rede.esquecer_tudo()
        self.srv = app.Servidor(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def pedir(self, metodo, caminho, corpo=None, cookie="", de_fora=True):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        cab = {"Cookie": cookie} if cookie else {}
        if corpo is not None:
            cab["Content-Type"] = "application/x-www-form-urlencoded"
        with mock.patch.object(acesso_rede, "eh_local", return_value=not de_fora):
            c.request(metodo, caminho, corpo, cab)
            r = c.getresponse()
            dados = r.read().decode("utf-8", "replace")
        c.close()
        return r, dados

    def entrar(self, senha):
        return self.pedir("POST", "/entrar", urlencode({"senha": senha}))

    def test_sem_senha_cadastrada_ninguem_de_fora_entra(self):
        for caminho in ("/", "/api/versao", "/app.js"):
            r, corpo = self.pedir("GET", caminho)
            self.assertEqual(r.status, 403, caminho)
        self.assertIn("senha", corpo.lower())
        self.assertEqual(self.entrar("qualquer-coisa")[0].status, 403)

    def test_neste_computador_nao_pede_senha(self):
        self.assertTrue(acesso_rede.definir_senha("segredo-de-teste")["ok"])
        self.assertEqual(self.pedir("GET", "/api/instancia", de_fora=False)[0].status, 200)

    def test_de_fora_so_entra_com_a_senha(self):
        acesso_rede.definir_senha("segredo-de-teste")
        r, corpo = self.pedir("GET", "/")
        self.assertEqual(r.status, 401)
        self.assertIn('name="senha"', corpo)
        self.assertEqual(self.pedir("POST", "/api/ativos", "x=1")[0].status, 401)
        self.assertEqual(self.pedir("DELETE", "/api/ativos/1")[0].status, 401)
        self.assertEqual(self.entrar("errada")[0].status, 401)
        r, _ = self.entrar("segredo-de-teste")
        self.assertEqual((r.status, r.getheader("Location")), (303, "/"))
        cookie = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertEqual(self.pedir("GET", "/api/instancia", cookie=cookie.split(";")[0])[0].status, 200)
        self.assertEqual(self.pedir("GET", "/api/instancia", cookie="carteirada=inventado")[0].status, 401)

    def test_muitas_tentativas_erradas_travam(self):
        acesso_rede.definir_senha("segredo-de-teste")
        for _ in range(acesso_rede.TENTATIVAS):
            self.entrar("errada")
        self.assertEqual(self.entrar("segredo-de-teste")[0].status, 429)

    def test_senha_curta_e_recusada_e_nao_fica_em_texto(self):
        self.assertFalse(acesso_rede.definir_senha("1234567")["ok"])
        self.assertFalse(acesso_rede.tem_senha())
        acesso_rede.definir_senha("segredo-de-teste")
        self.assertNotIn("segredo", db.get_config("senha_rede"))


class Chave(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": os.path.join(d.name, "t.db")})
        p.start()
        self.addCleanup(p.stop)
        db.init_db()
        acesso_rede.esquecer_tudo()
        self.addCleanup(acesso_rede.fechar)
        self.ip = mock.patch.object(acesso_rede, "ip_da_rede", return_value="192.0.2.5")
        self.ip.start()
        self.addCleanup(mock.patch.stopall)
        self.abertos = []

    def abrir(self, ip):
        self.abertos.append(ip)
        return app.Servidor(("127.0.0.1", 0), app.Handler)

    def test_sem_senha_nao_liga(self):
        self.assertFalse(acesso_rede.ligar(self.abrir)["ok"])
        self.assertEqual((self.abertos, acesso_rede.ip_aberto()), ([], ""))

    def test_liga_desliga_e_religa_so_no_mesmo_endereco(self):
        acesso_rede.definir_senha("segredo-de-teste")
        self.assertTrue(acesso_rede.ligar(self.abrir)["ok"])
        self.assertEqual(acesso_rede.ip_aberto(), "192.0.2.5")
        acesso_rede.fechar()                      # o app fechou: a escolha fica guardada
        self.assertEqual(acesso_rede.ip_aberto(), "")
        acesso_rede.religar(self.abrir)
        self.assertEqual(acesso_rede.ip_aberto(), "192.0.2.5")
        acesso_rede.fechar()
        with mock.patch.object(acesso_rede, "ip_da_rede", return_value="198.51.100.7"):   # outra rede
            acesso_rede.religar(self.abrir)
        self.assertEqual(acesso_rede.ip_aberto(), "")
        acesso_rede.ligar(self.abrir)
        acesso_rede.desligar()                    # desligado pela pessoa: não volta sozinho
        acesso_rede.religar(self.abrir)
        self.assertEqual(acesso_rede.ip_aberto(), "")


class Rotas(Porta):
    def mandar(self, corpo, de_fora, cookie=""):
        return self.pedir("POST", "/api/celular", json.dumps(corpo), cookie=cookie, de_fora=de_fora)

    def test_so_este_computador_liga_ou_troca_a_senha(self):
        acesso_rede.definir_senha("segredo-de-teste")
        cookie = self.entrar("segredo-de-teste")[0].getheader("Set-Cookie").split(";")[0]
        self.assertEqual(self.mandar({"ligar": False, "senha": "outra-senha"}, True, cookie)[0].status, 403)
        r, corpo = self.mandar({"ligar": True, "senha": "curta"}, False)
        self.assertEqual(r.status, 400)
        self.assertIn("8", json.loads(corpo)["erro"])
        r, corpo = self.pedir("GET", "/api/celular", de_fora=False)
        self.assertEqual({k: json.loads(corpo)[k] for k in ("ligado", "tem_senha", "local")},
                         {"ligado": False, "tem_senha": True, "local": True})


if __name__ == "__main__":
    unittest.main()
