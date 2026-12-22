"""Acompanhamento: reserva de emergência, meta de aporte, carteira contra CDI e IPCA e o relatório do mês."""
from __future__ import annotations

import html
import json
from datetime import date

from db import conectar

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


# ---------------------------------------------------------------- o que a pessoa escolheu

def _tabela(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS planejamento_config (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)")


def config(db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        _tabela(conn)
        c = {r["chave"]: json.loads(r["valor"]) for r in conn.execute("SELECT chave, valor FROM planejamento_config")}
    return {"gasto_mensal": 0.0, "reserva_meses": 6, "reserva_ativos": [], "aporte_meta": 0.0, **c}


def salvar(dados: dict, db_path: str | None = None) -> dict:
    """Grava só o que veio: a reserva e a meta de aporte têm formulários separados."""
    from planejamento import _valor
    novo = {}
    try:
        for chave in ("gasto_mensal", "aporte_meta"):
            if chave in dados:
                v = _valor(dados[chave] or 0)
                if not 0 <= v < 1e10:
                    return {"ok": False, "erro": "O valor precisa ser zero ou maior."}
                novo[chave] = v
        if "reserva_meses" in dados:
            m = int(dados["reserva_meses"] or 6)
            if not 1 <= m <= 60:
                return {"ok": False, "erro": "Escolha entre 1 e 60 meses."}
            novo["reserva_meses"] = m
        if "reserva_ativos" in dados:
            novo["reserva_ativos"] = [int(a) for a in dados["reserva_ativos"] or []]
    except (TypeError, ValueError):
        return {"ok": False, "erro": "Use um número, como 2.500,00."}
    with conectar(db_path) as conn:
        _tabela(conn)
        conn.executemany("INSERT OR REPLACE INTO planejamento_config (chave, valor) VALUES (?, ?)",
                         [(k, json.dumps(v)) for k, v in novo.items()])
    return {"ok": True}


# ---------------------------------------------------------------- reserva de emergência

def reserva(itens: list[dict], db_path: str | None = None) -> dict:
    c = config(db_path)
    meus = [i for i in itens if i.get("id") in c["reserva_ativos"]]
    atual = round(sum(float(i.get("valor_atual") or 0) for i in meus), 2)
    gasto, meses = c["gasto_mensal"], c["reserva_meses"]
    alvo = round(gasto * meses, 2)
    return {"gasto_mensal": gasto, "meses_meta": meses, "ativos": [i["id"] for i in meus], "atual": atual, "alvo": alvo,
            "falta": round(max(alvo - atual, 0), 2), "cobre_meses": round(atual / gasto, 1) if gasto else None,
            "pct": round(atual / alvo * 100, 1) if alvo else None}


# ---------------------------------------------------------------- aportes

def _movimentos(db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        return [dict(r) for r in conn.execute("SELECT ticker, data, tipo, quantidade, preco_unitario, valor_total, observacao "
                                              "FROM movimentacoes ORDER BY data, id")]


def _aportes_por_mes(movs: list[dict]) -> dict:
    """Quanto entrou (compras e aplicações) e saiu (vendas e resgates) por mês. O que já era da pessoa quando ela
    cadastrou ("posição inicial") não é dinheiro novo."""
    por_mes: dict[str, dict] = {}
    for m in movs:
        lado = "entrou" if m["tipo"] in ("compra", "aporte") else "saiu" if m["tipo"] in ("venda", "resgate") else None
        if not lado or str(m.get("observacao") or "").startswith("posição inicial"):
            continue
        valor = abs(float(m.get("valor_total") or 0)) or float(m.get("quantidade") or 0) * float(m.get("preco_unitario") or 0)
        x = por_mes.setdefault(m["data"][:7], {"entrou": 0.0, "saiu": 0.0})
        x[lado] += valor
    return por_mes


def _ultimos_meses(hoje: date, n: int) -> list[str]:
    total = hoje.year * 12 + hoje.month - 1
    return [f"{t // 12}-{t % 12 + 1:02d}" for t in range(total, total - n, -1)]


def aportes(hoje: date | None = None, db_path: str | None = None, movs: list[dict] | None = None) -> dict:
    hoje = hoje or date.today()
    meta = config(db_path)["aporte_meta"]
    por_mes = _aportes_por_mes(_movimentos(db_path) if movs is None else movs)
    meses = []
    for mes in _ultimos_meses(hoje, 6):
        x = por_mes.get(mes, {"entrou": 0.0, "saiu": 0.0})
        liquido = round(x["entrou"] - x["saiu"], 2)
        meses.append({"mes": mes, "entrou": round(x["entrou"], 2), "saiu": round(x["saiu"], 2), "liquido": liquido,
                      "pct": round(liquido / meta * 100, 1) if meta else None, "parcial": mes == hoje.strftime("%Y-%m")})
    return {"meta": meta, "meses": meses}


# ---------------------------------------------------------------- carteira contra CDI e IPCA

def ipca_do_mes() -> dict:
    """{"AAAA-MM": % do mês} publicado pelo Banco Central."""
    try:
        import bolsa_historica as bh
        conn = bh.conectar()
        try:
            return {f"{str(d)[:4]}-{str(d)[4:6]}": v for d, v in conn.execute("SELECT data, valor FROM indicador WHERE serie='ipca'")}
        finally:
            conn.close()
    except Exception:
        return {}


def comparar(meses: list[dict], ipca: dict, hoje: date | None = None) -> dict:
    """Acumula só os meses em que os três números existem: comparar a carteira de 12 meses com IPCA de 11 mente."""
    hoje = hoje or date.today()
    linhas = [{"mes": m["mes"], "carteira": m["rentabilidade_pct"], "cdi": m.get("cdi_pct"), "ipca": ipca.get(m["mes"]),
               "parcial": bool(m.get("parcial"))} for m in meses if m.get("rentabilidade_pct") is not None]
    completos = [x for x in linhas if x["cdi"] is not None and x["ipca"] is not None and not x["parcial"]]

    def somar(rotulo: str, lista: list[dict]) -> dict | None:
        if not lista:
            return None
        f = {k: 1.0 for k in ("carteira", "cdi", "ipca")}
        for x in lista:
            for k in f:
                f[k] *= 1 + x[k] / 100
        return {"rotulo": rotulo, "de": lista[0]["mes"], "ate": lista[-1]["mes"], "meses": len(lista),
                **{k + "_pct": round((v - 1) * 100, 2) for k, v in f.items()},
                "real_pct": round((f["carteira"] / f["ipca"] - 1) * 100, 2)}

    periodos = [somar("Este ano", [x for x in completos if x["mes"][:4] == str(hoje.year)]), somar("Últimos 12 meses", completos[-12:])]
    return {"periodos": [p for p in periodos if p], "meses": linhas[-12:][::-1]}


def rendimento() -> dict:
    from carteira_avancada import historico_mensal
    return comparar(historico_mensal().get("meses") or [], ipca_do_mes())


def painel(itens: list[dict]) -> dict:
    return {"reserva": reserva(itens), "aportes": aportes()}


# ---------------------------------------------------------------- relatório do mês

def dados_do_mes(mes: str, hoje: date | None = None) -> dict:
    import imposto
    import planejamento
    from carteira_avancada import historico_mensal
    from dividendos import dashboard_dividendos
    hoje = hoje or date.today()
    movs = _movimentos()
    try:
        proventos = {m["periodo"]: m["valor"] for m in dashboard_dividendos()["series"]["mensal"]}
    except Exception:
        proventos = {}
    hist = next((m for m in historico_mensal().get("meses") or [] if m["mes"] == mes), None)
    fech = next((m for m in planejamento.fechamentos(proventos) if m["mes"] == mes), None)
    ap = imposto.apurar(int(mes[:4]), hoje=hoje)
    mi = next((m for m in ap.get("meses") or [] if m["mes"] == mes), None)
    return {"mes": mes, "parcial": mes == hoje.strftime("%Y-%m"),
            "aporte": _aportes_por_mes(movs).get(mes, {"entrou": 0.0, "saiu": 0.0}), "meta": config()["aporte_meta"],
            "operacoes": [m for m in movs if m["data"][:7] == mes], "proventos": float(proventos.get(mes) or 0),
            "rentabilidade": hist, "ipca": ipca_do_mes().get(mes), "fechamento": fech, "imposto": mi}


def _brl(v) -> str:
    return "R$ " + f"{float(v or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v) -> str:
    return "ainda não publicado" if v is None else f"{v:.2f}%".replace(".", ",")


def pagina(d: dict) -> str:
    """Uma página só, sem script: a pessoa lê, imprime ou salva em PDF pelo navegador."""
    import imposto
    e = lambda s: html.escape(str(s))
    nome = f"{MESES[int(d['mes'][5:7]) - 1]} de {d['mes'][:4]}"
    linha = lambda rot, val: f"<tr><td>{e(rot)}</td><td class='n'>{e(val)}</td></tr>"
    ap, f, h, mi = d["aporte"], d["fechamento"], d["rentabilidade"], d["imposto"]
    dinheiro = [linha("Entrou (compras e aplicações)", _brl(ap["entrou"])), linha("Saiu (vendas e resgates)", _brl(ap["saiu"])),
                linha("Dinheiro novo no mês", _brl(ap["entrou"] - ap["saiu"]))]
    if d["meta"]:
        dinheiro.append(linha("Meta de aporte", _brl(d["meta"])))
    patr = ([linha("Patrimônio no começo", _brl(f["inicio"])), linha("Patrimônio no fim", _brl(f["fim"])),
             linha("Dinheiro cadastrado ou aplicado no período", _brl(f["aportes"])), linha("Valorização", _brl(f["valorizacao"])), linha("Período registrado", f"{f['desde'][8:]}/{f['desde'][5:7]} a {f['ate'][8:]}/{f['ate'][5:7]}")]
            if f else [linha("Patrimônio", "o app não tinha registro diário neste mês")])
    rend = ([linha("Sua carteira (papéis da B3)", _pct(h.get("rentabilidade_pct"))), linha("CDI", _pct(h.get("cdi_pct"))), linha("IPCA", _pct(d["ipca"]))]
            if h and h.get("rentabilidade_pct") is not None else [linha("Rentabilidade", "sem papéis da B3 medidos no mês")])
    guias = imposto.darfs(mi) if mi else []
    imp = [linha(f"DARF{' de cripto' if g.get('cripto') else ''} (código {g['codigo']})", f"{_brl(g['valor'])}, vence {g['vencimento'][8:]}/{g['vencimento'][5:7]}")
           for g in guias] or [linha("DARF do mês", "nada a pagar")]
    ops = "".join(f"<tr><td>{m['data'][8:]}/{m['data'][5:7]}</td><td>{e(m['tipo'])}</td><td>{e(m['ticker'])}</td>"
                  f"<td class='n'>{e(_brl(abs(float(m['valor_total'] or 0)) or float(m['quantidade'] or 0) * float(m['preco_unitario'] or 0)))}</td></tr>"
                  for m in d["operacoes"])
    bloco = lambda titulo, linhas: f"<h2>{titulo}</h2><table>{''.join(linhas)}</table>"
    return f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Relatório de {e(nome)}</title><style>
body{{font:14px/1.5 -apple-system,system-ui,sans-serif;max-width:680px;margin:24px auto;padding:0 16px;color:#1a1a1a;background:#fff}}
h1{{font-size:22px;margin:0}} h2{{font-size:15px;margin:20px 0 6px;border-bottom:2px solid #e8b931;padding-bottom:3px}}
table{{width:100%;border-collapse:collapse}} td{{padding:4px 0;border-bottom:1px solid #eee}} .n{{text-align:right;font-variant-numeric:tabular-nums}}
p{{color:#666;margin:4px 0}}</style>
<h1>Relatório de {e(nome)}</h1><p>Carteirada{" · mês ainda em andamento" if d["parcial"] else ""} · para salvar em PDF, use Imprimir (⌘P)</p>
{bloco("Aportes", dinheiro)}{bloco("Proventos", [linha("Recebidos no mês", _brl(d["proventos"]))])}{bloco("Patrimônio", patr)}
{bloco("Rentabilidade", rend)}{bloco("Imposto", imp)}<h2>Operações do mês</h2>{f"<table>{ops}</table>" if ops else "<p>Nenhuma.</p>"}</html>"""
