"""Agenda: as datas da carteira num arquivo .ics, para abrir no Google Agenda, no Calendário do Mac ou no Outlook.

Entram a data com e o pagamento dos proventos dos papéis da carteira e o vencimento dos DARFs, sempre de hoje em
diante. Cada evento é de dia inteiro e tem identificador fixo (papel e data, ou mês do DARF): importar de novo
atualiza em vez de duplicar, nos programas que respeitam o identificador.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from db import conectar
from imposto import apurar, darfs
from robo import brl

MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
         "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")


def _proventos() -> list[dict]:
    with conectar() as c:
        return [dict(r) for r in c.execute(
            "SELECT ticker, data_com, data_pagamento, valor_liquido, quantidade_elegivel FROM proventos "
            "WHERE status != 'CANCELADO' AND UPPER(ticker) IN (SELECT UPPER(ticker) FROM ativos)")]


def _dia(texto: str | None) -> date | None:
    try:
        return date.fromisoformat((texto or "")[:10])
    except ValueError:
        return None


def eventos(hoje: date | None = None) -> list[dict]:
    """[{uid, data, titulo}] em ordem de data."""
    hoje = hoje or date.today()
    datas_com: set[tuple] = set()
    pagamentos: dict[tuple, float] = {}
    for p in _proventos():
        tk = p["ticker"].upper()
        com, pag = _dia(p["data_com"]), _dia(p["data_pagamento"])
        if com and com >= hoje:
            datas_com.add((com, tk))
        # quantidade zero é "você não tinha o papel na data com": não há dinheiro para anunciar
        if pag and pag >= hoje and p["quantidade_elegivel"] != 0:
            pagamentos[(pag, tk)] = pagamentos.get((pag, tk), 0.0) + float(p["valor_liquido"] or 0)

    out = [{"uid": f"datacom-{tk}-{d:%Y%m%d}", "data": d, "titulo": f"{tk} · data com"} for d, tk in datas_com]
    out += [{"uid": f"pagamento-{tk}-{d:%Y%m%d}", "data": d,
             "titulo": f"{tk} · cai na conta" + (f" ({brl(v)})" if v > 0 else "")} for (d, tk), v in pagamentos.items()]
    # o DARF de dezembro vence em janeiro: olha também o ano anterior
    for ano in (hoje.year - 1, hoje.year):
        for m in apurar(ano, hoje=hoje).get("meses", []):
            for darf in darfs(m):
                venc = _dia(darf["vencimento"])
                if venc and venc >= hoje:
                    sufixo = "-cripto" if darf.get("cripto") else ""
                    out.append({"uid": f"darf-{m['mes']}{sufixo}", "data": venc,
                                "titulo": f"DARF de {MESES[int(m['mes'][5:7]) - 1]}{' (cripto)' if sufixo else ''} vence ({brl(darf['valor'])})"})
    return sorted(out, key=lambda e: (e["data"], e["uid"]))


def _linha(texto: str) -> str:
    """Quebra em no máximo 75 bytes por linha, como pede o formato (a continuação começa com espaço)."""
    partes, atual = [], ""
    for letra in texto:
        if len((atual + letra).encode("utf-8")) > 75:
            partes.append(atual)
            atual = " "
        atual += letra
    return "\r\n".join(partes + [atual])


def _texto(valor: str) -> str:
    return valor.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")


def gerar_ics(hoje: date | None = None) -> str:
    """O arquivo pronto, ou "" quando não há nenhuma data pela frente."""
    lista = eventos(hoje)
    if not lista:
        return ""
    agora = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Carteirada//Agenda//PT-BR", "CALSCALE:GREGORIAN"]
    for e in lista:
        linhas += ["BEGIN:VEVENT", f"UID:{e['uid']}@carteirada", f"DTSTAMP:{agora}",
                   f"DTSTART;VALUE=DATE:{e['data']:%Y%m%d}", f"DTEND;VALUE=DATE:{e['data'] + timedelta(days=1):%Y%m%d}",
                   f"SUMMARY:{_texto(e['titulo'])}", "TRANSP:TRANSPARENT", "END:VEVENT"]
    linhas.append("END:VCALENDAR")
    return "".join(_linha(x) + "\r\n" for x in linhas)
