"""Voltar atrás numa importação: antes de importar, guarda uma cópia do que a importação muda (carteira, compras e
vendas e créditos do extrato). O resto do banco, que é histórico de mercado e pesa dezenas de MB, não precisa."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from db import conectar, get_db_path

TABELAS = ("ativos", "movimentacoes", "proventos_extrato")
GUARDAR = 5


def _pasta(db_path: str | None) -> str:
    return os.path.join(os.path.dirname(db_path or get_db_path()), "desfazer")


def _tabelas(conn, esquema: str) -> set[str]:
    return {r[0] for r in conn.execute(f"SELECT name FROM {esquema}.sqlite_master WHERE type = 'table'")}


@contextmanager
def _com_copia(arquivo: str, db_path: str | None):
    with conectar(db_path) as conn:
        conn.commit()
        conn.execute("ATTACH DATABASE ? AS copia", (arquivo,))
        try:
            yield conn
            conn.commit()
        finally:
            conn.rollback()
            conn.execute("DETACH DATABASE copia")


def guardar(rotulo: str, db_path: str | None = None) -> str:
    pasta = _pasta(db_path)
    os.makedirs(pasta, exist_ok=True)
    arquivo = os.path.join(pasta, datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".db")
    with _com_copia(arquivo, db_path) as conn:
        for t in TABELAS:
            if t in _tabelas(conn, "main"):
                conn.execute(f"CREATE TABLE copia.{t} AS SELECT * FROM main.{t}")
        conn.execute("CREATE TABLE copia.sobre (rotulo TEXT)")
        conn.execute("INSERT INTO copia.sobre VALUES (?)", (rotulo,))
    return arquivo


def _mudou(arquivo: str, db_path: str | None) -> bool:
    with _com_copia(arquivo, db_path) as conn:
        antes, agora = _tabelas(conn, "copia"), _tabelas(conn, "main")
        for t in TABELAS:
            if t not in agora:
                continue
            if t not in antes:
                if conn.execute(f"SELECT 1 FROM main.{t} LIMIT 1").fetchone():
                    return True
                continue
            for a, b in (("main", "copia"), ("copia", "main")):
                if conn.execute(f"SELECT 1 FROM (SELECT * FROM {a}.{t} EXCEPT SELECT * FROM {b}.{t}) LIMIT 1").fetchone():
                    return True
    return False


def _arquivos(db_path: str | None) -> list[str]:
    pasta = _pasta(db_path)
    if not os.path.isdir(pasta):
        return []
    return sorted((f for f in os.listdir(pasta) if f.endswith(".db")), reverse=True)


@contextmanager
def ponto(rotulo: str, db_path: str | None = None):
    """Envolve uma importação: a cópia só fica se alguma coisa mudou (repetir um arquivo não gasta lugar)."""
    arquivo = guardar(rotulo, db_path)
    try:
        yield
    finally:
        if not _mudou(arquivo, db_path):
            os.remove(arquivo)
        for velho in _arquivos(db_path)[GUARDAR:]:
            os.remove(os.path.join(_pasta(db_path), velho))


def listar(db_path: str | None = None) -> list[dict]:
    out = []
    for f in _arquivos(db_path):
        conn = sqlite3.connect(os.path.join(_pasta(db_path), f))
        try:
            rotulo = conn.execute("SELECT rotulo FROM sobre").fetchone()[0]
        except sqlite3.Error:
            continue
        finally:
            conn.close()
        q = datetime.strptime(f[:15], "%Y%m%d-%H%M%S")
        out.append({"id": f, "rotulo": rotulo, "quando": q.strftime("%d/%m %H:%M")})
    return out


def voltar(id_: str, db_path: str | None = None) -> dict:
    """Deixa a carteira como estava naquele ponto. Antes, guarda o estado atual, para dar para voltar da volta."""
    item = next((i for i in listar(db_path) if i["id"] == id_), None)   # só o que está na lista: nada de caminho de fora
    if not item:
        return {"ok": False, "erro": "Essa cópia não existe mais."}
    arquivo = os.path.join(_pasta(db_path), item["id"])
    with ponto("voltar atrás (" + item["rotulo"] + ")", db_path):
        with _com_copia(arquivo, db_path) as conn:
            antes, agora = _tabelas(conn, "copia"), _tabelas(conn, "main")
            for t in TABELAS:
                if t not in agora:
                    continue
                conn.execute(f"DELETE FROM main.{t}")
                if t in antes:
                    cols = ", ".join(r[1] for r in conn.execute(f"PRAGMA copia.table_info({t})"))
                    conn.execute(f"INSERT INTO main.{t} ({cols}) SELECT {cols} FROM copia.{t}")
    try:
        import vivo
        vivo.invalidar()
    except Exception:
        pass
    return {"ok": True}
