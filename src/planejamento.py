"""Planejamento da carteira: vencimentos da renda fixa, objetivos (quanto já tem para cada finalidade) e fechamento do mês."""
from __future__ import annotations

import json
from datetime import date

from db import agora_iso, conectar

AVISO_DIAS = 60


def _data(s) -> date | None:
    try:
        return date.fromisoformat(str(s or "")[:10])
    except ValueError:
        return None


def vencimentos(itens: list[dict], hoje: date | None = None) -> dict:
    hoje = hoje or date.today()
    com, sem = [], []
    for it in itens:
        if it.get("classe") != "renda_fixa":
            continue
        base = {"id": it.get("id"), "ticker": it.get("ticker"), "nome": it.get("nome"), "valor": round(float(it.get("valor_atual") or 0), 2)}
        venc = _data(it.get("data_vencimento"))
        if not venc:
            sem.append(base)
            continue
        dias = (venc - hoje).days
        com.append({**base, "vencimento": venc.isoformat(), "dias": dias,
                    "situacao": "vencido" if dias < 0 else "perto" if dias <= AVISO_DIAS else "longe"})
    com.sort(key=lambda x: x["vencimento"])
    return {"com_data": com, "sem_data": sem, "avisar": sum(x["situacao"] != "longe" for x in com), "aviso_dias": AVISO_DIAS}


# ---------------------------------------------------------------- objetivos

def _tabelas(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS objetivos (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, "
                 "meta REAL NOT NULL, prazo TEXT DEFAULT '', criado_em TEXT NOT NULL)")
    # ativo_id é a chave: o mesmo dinheiro não conta em dois objetivos
    conn.execute("CREATE TABLE IF NOT EXISTS objetivo_ativos (ativo_id INTEGER PRIMARY KEY, objetivo_id INTEGER NOT NULL)")


def _valor(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v or "").replace("R$", "").replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t)


def salvar_objetivo(dados: dict, db_path: str | None = None) -> dict:
    nome = str(dados.get("nome") or "").strip()[:80]
    prazo = str(dados.get("prazo") or "").strip()
    if not nome:
        return {"ok": False, "erro": "Dê um nome ao objetivo."}
    try:
        meta = _valor(dados.get("meta"))
        ativos = [int(a) for a in (dados.get("ativos") or [])]
        oid = int(dados["id"]) if dados.get("id") else None
    except (TypeError, ValueError):
        return {"ok": False, "erro": "A meta precisa ser um valor em reais, como 5.000,00."}
    if not 0 < meta < 1e12:
        return {"ok": False, "erro": "A meta precisa ser maior que zero."}
    if prazo and not _data(prazo):
        return {"ok": False, "erro": "O prazo precisa ser uma data."}
    with conectar(db_path) as conn:
        _tabelas(conn)
        if oid is None:
            oid = conn.execute("INSERT INTO objetivos (nome, meta, prazo, criado_em) VALUES (?, ?, ?, ?)",
                               (nome, meta, prazo, agora_iso())).lastrowid
        elif not conn.execute("UPDATE objetivos SET nome = ?, meta = ?, prazo = ? WHERE id = ?", (nome, meta, prazo, oid)).rowcount:
            return {"ok": False, "erro": "Objetivo não encontrado."}
        conn.execute("DELETE FROM objetivo_ativos WHERE objetivo_id = ?", (oid,))
        conn.executemany("INSERT OR REPLACE INTO objetivo_ativos (ativo_id, objetivo_id) VALUES (?, ?)", [(a, oid) for a in ativos])
    return {"ok": True, "id": oid}


def excluir_objetivo(objetivo_id, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        _tabelas(conn)
        n = conn.execute("DELETE FROM objetivos WHERE id = ?", (int(objetivo_id),)).rowcount
        conn.execute("DELETE FROM objetivo_ativos WHERE objetivo_id = ?", (int(objetivo_id),))
    return {"ok": True} if n else {"ok": False, "erro": "Objetivo não encontrado."}


def objetivos(itens: list[dict], hoje: date | None = None, db_path: str | None = None) -> list[dict]:
    hoje = hoje or date.today()
    with conectar(db_path) as conn:
        _tabelas(conn)
        lista = [dict(r) for r in conn.execute("SELECT id, nome, meta, prazo FROM objetivos ORDER BY id")]
        de_quem = {r["ativo_id"]: r["objetivo_id"] for r in conn.execute("SELECT ativo_id, objetivo_id FROM objetivo_ativos")}
    for o in lista:
        meus = [it for it in itens if de_quem.get(it.get("id")) == o["id"]]
        atual = round(sum(float(it.get("valor_atual") or 0) for it in meus), 2)
        falta = round(max(o["meta"] - atual, 0), 2)
        prazo = _data(o["prazo"])
        meses = max((prazo.year - hoje.year) * 12 + prazo.month - hoje.month, 0) if prazo else None
        o.update(ativos=[it["id"] for it in meus], atual=atual, falta=falta, pct=round(atual / o["meta"] * 100, 1), meses=meses,
                 por_mes=round(falta / max(meses, 1), 2) if meses is not None else None)
    return lista


# ---------------------------------------------------------------- fechamento do mês

def _cdi(d0: str, d1: str) -> float | None:
    from carteira_avancada import _cdi_entre
    return _cdi_entre(d0, d1)


def fechamentos(proventos_por_mes: dict, hoje: date | None = None, db_path: str | None = None) -> list[dict]:
    """Um fechamento por mês com registro diário: parte do último dia do mês anterior (no primeiro, da primeira foto).
    Dinheiro novo é o quanto o valor aplicado mudou; o resto da diferença de patrimônio é valorização."""
    hoje = hoje or date.today()
    with conectar(db_path) as conn:
        fotos = [dict(r) for r in conn.execute("SELECT data, valor_total_brl AS v, total_investido_brl AS i FROM snapshots_patrimonio ORDER BY data")]
    meses: dict[str, list] = {}
    for f in fotos:
        meses.setdefault(f["data"][:7], []).append(f)
    saida, anterior = [], None
    for mes, fs in meses.items():
        ini, fim = anterior or fs[0], fs[-1]
        variacao, aportes = fim["v"] - ini["v"], fim["i"] - ini["i"]
        cdi = _cdi(ini["data"], fim["data"]) if ini["data"] < fim["data"] else None
        saida.append({"mes": mes, "desde": ini["data"], "ate": fim["data"], "inicio": round(ini["v"], 2), "fim": round(fim["v"], 2),
                      "variacao": round(variacao, 2), "aportes": round(aportes, 2), "valorizacao": round(variacao - aportes, 2),
                      "proventos": round(float(proventos_por_mes.get(mes) or 0), 2),
                      "cdi_pct": None if cdi is None else round(cdi, 2), "parcial": mes == hoje.strftime("%Y-%m")})
        anterior = fim
    return saida[::-1]


def renda_fixa(itens: list[dict], hoje: date | None = None, db_path: str | None = None) -> dict | None:
    """Total em renda fixa e quanto rendeu (bruto). No mês, compara o lucro (valor − aplicado) de cada aplicação com o
    da foto do fim do mês anterior, ou a primeira do mês: dinheiro novo aumenta os dois lados e não vira rendimento."""
    hoje = hoje or date.today()
    meus = [i for i in itens if i.get("classe") == "renda_fixa"]
    if not meus:
        return None
    total = sum(float(i.get("valor_atual") or 0) for i in meus)
    aplicado = sum(float(i.get("investido") or 0) for i in meus)
    with conectar(db_path) as conn:
        fotos = conn.execute("SELECT data, detalhe_json FROM snapshots_patrimonio WHERE data < ? ORDER BY data", (hoje.isoformat(),)).fetchall()
    antes, do_mes = None, None
    for f in fotos:
        try:
            rf = json.loads(f["detalhe_json"] or "{}").get("rf")
        except ValueError:
            continue
        if not rf:
            continue
        if f["data"][:7] < hoje.strftime("%Y-%m"):
            antes = (f["data"], rf)
        elif do_mes is None:
            do_mes = (f["data"], rf)
    base = antes or do_mes
    mes = None
    if base:
        ganhos = [(float(i.get("valor_atual") or 0) - float(i.get("investido") or 0)) - (base[1][i["ticker"]][0] - base[1][i["ticker"]][1])
                  for i in meus if i.get("ticker") in base[1]]
        mes = round(sum(ganhos), 2) if ganhos else None
    return {"total": round(total, 2), "aplicado": round(aplicado, 2), "rendeu": round(total - aplicado, 2),
            "mes": mes, "desde": base[0] if mes is not None else None}


def corrigir_aplicado(ticker: str, antes: float, depois: float, db_path: str | None = None) -> None:
    """A pessoa corrigiu quanto tinha aplicado (não pôs nem tirou dinheiro): as fotos guardadas passam a usar o valor
    certo, para a correção não aparecer como dinheiro novo nem como perda no mês."""
    delta = depois - antes
    if abs(delta) < 0.005:
        return
    with conectar(db_path) as conn:
        for f in conn.execute("SELECT data, total_investido_brl, detalhe_json FROM snapshots_patrimonio").fetchall():
            try:
                det = json.loads(f["detalhe_json"] or "{}")
            except ValueError:
                continue
            posicoes = det.get("posicoes") or {}
            rf = det.get("rf") or {}
            if ticker not in rf and ticker not in posicoes:   # foto de antes de ele entrar na carteira
                continue
            if ticker in rf:
                rf[ticker][1] = round(rf[ticker][1] + delta, 2)
            conn.execute("UPDATE snapshots_patrimonio SET total_investido_brl = ?, detalhe_json = ? WHERE data = ?",
                         (round(float(f["total_investido_brl"] or 0) + delta, 2), json.dumps(det, ensure_ascii=False), f["data"]))


def painel() -> dict:
    from dividendos import dashboard_dividendos
    from lobos import consolidar_carteira
    itens = consolidar_carteira()["itens"]
    try:
        por_mes = {m["periodo"]: m["valor"] for m in dashboard_dividendos()["series"]["mensal"]}
    except Exception:
        por_mes = {}
    import acompanhamento
    return {"ok": True, **acompanhamento.painel(itens), "vencimentos": vencimentos(itens), "objetivos": objetivos(itens), "renda_fixa": renda_fixa(itens), "fechamentos": fechamentos(por_mes),
            "ativos": [{"id": i.get("id"), "ticker": i.get("ticker"), "nome": i.get("nome"),
                        "valor": round(float(i.get("valor_atual") or 0), 2)} for i in itens if i.get("id") is not None]}
