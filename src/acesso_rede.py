"""Senha para quem abre o Carteirada de outro aparelho da rede (o celular). Neste computador nada muda."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import socket
import threading
import time
from http.cookies import CookieError, SimpleCookie

from db import get_config, set_config

SENHA_MINIMA = 8
TENTATIVAS = 5
ESPERA_S = 300
VALE_S = 30 * 24 * 3600
_sessoes: dict[str, float] = {}       # na memória: fechou o app, o celular pede a senha de novo
_erros: dict[str, list[float]] = {}


def eh_local(ip: str) -> bool:
    return ip.startswith("127.") or ip in ("::1", "::ffff:127.0.0.1")


def _resumo(senha: str, sal: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, 300_000).hex()


def definir_senha(senha: str) -> dict:
    if len(senha) < SENHA_MINIMA:
        return {"ok": False, "erro": f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres."}
    sal = secrets.token_bytes(16)
    set_config("senha_rede", f"{sal.hex()}${_resumo(senha, sal)}")
    _sessoes.clear()
    return {"ok": True}


def tem_senha() -> bool:
    return "$" in get_config("senha_rede")


def esquecer_tudo() -> None:
    _sessoes.clear()
    _erros.clear()


def travado(ip: str) -> bool:
    agora = time.time()
    _erros[ip] = [t for t in _erros.get(ip, []) if agora - t < ESPERA_S]
    return len(_erros[ip]) >= TENTATIVAS


def entrar(ip: str, senha: str) -> str | None:
    """Devolve a chave da sessão quando a senha confere; senão, conta o erro."""
    sal, _, certo = get_config("senha_rede").partition("$")
    if certo and hmac.compare_digest(_resumo(senha, bytes.fromhex(sal)), certo):
        _erros.pop(ip, None)
        chave = secrets.token_urlsafe(32)
        _sessoes[chave] = time.time() + VALE_S
        return chave
    _erros.setdefault(ip, []).append(time.time())
    return None


def sessao_valida(cabecalho_cookie: str) -> bool:
    try:
        c = SimpleCookie(cabecalho_cookie or "").get("carteirada")
    except CookieError:
        return False
    return bool(c) and _sessoes.get(c.value, 0) > time.time()


def pagina(recado: str, com_formulario: bool = True) -> bytes:
    form = ('<form method="post" action="/entrar"><input type="password" name="senha" aria-label="Senha" placeholder="Senha" '
            'data-testid="entrar-senha" autocomplete="current-password" required autofocus>'
            '<button type="submit" data-testid="entrar-botao">Entrar</button></form>') if com_formulario else ""
    return ('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Carteirada · Entrar</title><style>body{font:16px system-ui;background:#0b0b0b;color:#eee;max-width:320px;margin:15vh auto;padding:0 20px}'
            'input,button{box-sizing:border-box;width:100%;font:inherit;padding:12px;margin-top:10px;border-radius:10px;border:1px solid #444;background:#161616;color:#eee}'
            f'button{{background:#f0b429;color:#111;border:0}}</style><h1>Carteirada</h1><p>{recado}</p>{form}</html>').encode("utf-8")


# ---------------------------------------------------------------- a chave "Abrir no celular"
# Um segundo servidor, só no endereço da rede, ligado e desligado sem reiniciar o app.
_rede: dict = {}


def ip_da_rede() -> str:
    """O endereço deste computador na rede local (o UDP não envia nada: só escolhe a interface)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        except OSError:
            return ""
    return "" if ip.startswith("127.") else ip


def ip_aberto() -> str:
    return _rede.get("ip", "")


def ligar(abrir) -> dict:
    """abrir(ip) devolve o servidor já preso ao endereço."""
    if not tem_senha():
        return {"ok": False, "erro": "Crie uma senha antes de ligar."}
    ip = ip_da_rede()
    if not ip:
        return {"ok": False, "erro": "Este computador não está numa rede. Conecte ao Wi-Fi e tente de novo."}
    if ip != ip_aberto():
        fechar()
        try:
            srv = abrir(ip)
        except OSError as e:
            return {"ok": False, "erro": f"Não deu para abrir para a rede ({e})."}
        threading.Thread(target=srv.serve_forever, daemon=True, name="rede-celular").start()
        _rede.update(ip=ip, srv=srv)
    set_config("celular_rede", ip)
    return {"ok": True}


def fechar() -> None:
    srv = _rede.pop("srv", None)
    _rede.pop("ip", None)
    _sessoes.clear()
    if srv:
        srv.shutdown()
        srv.server_close()


def desligar() -> dict:
    set_config("celular_rede", "")
    fechar()
    return {"ok": True}


def religar(abrir) -> None:
    """Ao abrir o app, volta a ligar só se o computador está no mesmo endereço de quando a pessoa ligou:
    em outra rede (um café, o trabalho) fica desligado até ela pedir."""
    ip = get_config("celular_rede")
    if ip and ip == ip_da_rede():
        ligar(abrir)
