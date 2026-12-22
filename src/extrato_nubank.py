"""Importa o Extrato de Custódia do Nubank (PDF), só com a biblioteca padrão.

O que entra são as caixinhas (RDB), que a B3 não mostra: cada uma vira uma aplicação de renda fixa com o saldo e a data
do extrato, rendendo 100% do CDI dali em diante. O PDF não traz quanto foi aplicado nem quando; o valor aplicado começa
igual ao primeiro saldo, e a pessoa pode corrigir. Ações e FIIs do PDF já vêm do extrato da B3: aqui são só conferidos,
nunca viram compra. Nome, CPF e endereço do cabeçalho não são lidos para lugar nenhum."""
import base64
import re
import unicodedata
import zlib

from db import agora_iso, conectar

_TEXTO = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>")
_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}
_DINHEIRO = re.compile(r"^-?\d{1,3}(\.\d{3})*,\d{2}$")
ERRO_FORMATO = "Este arquivo não parece o Extrato de Custódia do Nubank (PDF)."


# ------------------------------------------------------------------ PDF
def _objetos(dados: bytes) -> dict[int, bytes]:
    return {int(m.group(1)): m.group(2) for m in re.finditer(rb"(\d+) 0 obj\b(.*?)endobj", dados, re.S)}


def _fluxo(obj: bytes) -> bytes:
    m = re.search(rb"stream\r?\n(.*?)\r?\n?endstream", obj, re.S)
    if not m:
        return b""
    if b"FlateDecode" not in obj[:m.start()]:
        return m.group(1)
    try:
        return zlib.decompressobj().decompress(m.group(1), 20_000_000)
    except zlib.error:
        return b""


def _mapa_de_letras(cmap: bytes) -> dict[int, str]:
    mapa: dict[int, str] = {}
    for bloco in re.findall(rb"beginbfchar(.*?)endbfchar", cmap, re.S):
        for a, b in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloco):
            mapa[int(a, 16)] = bytes.fromhex(b.decode()).decode("utf-16-be", "replace")
    for bloco in re.findall(rb"beginbfrange(.*?)endbfrange", cmap, re.S):
        for a, b, c in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloco):
            for i in range(int(a, 16), min(int(b, 16), int(a, 16) + 65535) + 1):
                mapa[i] = chr(int(c, 16) + i - int(a, 16))
    return mapa


def _decodificar(token: bytes, mapa: dict[int, str]) -> str:
    if token[:1] == b"<":
        cru = bytes.fromhex(token[1:-1].decode())
    else:
        cru = re.sub(rb"\\([0-7]{1,3}|.)", lambda m: bytes([int(m[1], 8) & 255]) if m[1][:1].isdigit() else _ESCAPES.get(m[1], m[1]),
                     token[1:-1], flags=re.S)
    return "".join(mapa.get(int.from_bytes(cru[i:i + 2], "big"), "") for i in range(0, len(cru), 2))


def linhas_do_pdf(dados: bytes) -> list[list[str]]:
    """Linhas de células, na ordem de leitura. O Nubank escreve um bloco de texto por célula, e as células de uma
    linha têm a mesma altura."""
    objs = _objetos(dados)
    mapas: dict[int, dict] = {}
    linhas: list[list[str]] = []
    for num in sorted(objs):
        pagina = objs[num]
        if not re.search(rb"/Type\s*/Page(?![a-zA-Z])", pagina):
            continue
        rec = re.search(rb"/Resources\s+(\d+) 0 R", pagina)
        recursos = objs.get(int(rec.group(1)), b"") if rec else pagina
        dicionario = re.search(rb"/Font\s+(\d+) 0 R", recursos)   # a lista de fontes pode ser um objeto à parte
        if dicionario:
            recursos = objs.get(int(dicionario.group(1)), b"")
        fontes = {}
        for nome, ref in re.findall(rb"/(F\w+)\s+(\d+) 0 R", recursos):
            ref = int(ref)
            if ref not in mapas:
                tu = re.search(rb"/ToUnicode\s+(\d+) 0 R", objs.get(ref, b""))
                mapas[ref] = _mapa_de_letras(_fluxo(objs.get(int(tu.group(1)), b""))) if tu else {}
            fontes[nome] = mapas[ref]
        celulas: dict[int, list] = {}
        conteudos = re.search(rb"/Contents\s*(\[.*?\]|\d+ 0 R)", pagina, re.S)
        for ref in re.findall(rb"(\d+) 0 R", conteudos.group(1)) if conteudos else []:
            for bloco in re.findall(rb"\bBT\b(.*?)\bET\b", _fluxo(objs.get(int(ref), b"")), re.S):
                fonte = re.search(rb"/(F\w+)\s+[\d.]+\s+Tf", bloco)
                pos = re.search(rb"([\d.\-]+)\s+([\d.\-]+)\s+Tm", bloco)
                if not fonte or not pos:
                    continue
                texto = "".join(_decodificar(t, fontes.get(fonte.group(1), {})) for t in _TEXTO.findall(bloco)).strip()
                if texto:
                    celulas.setdefault(round(float(pos.group(2))), []).append((float(pos.group(1)), texto))
        linhas += [[t for _, t in sorted(celulas[y])] for y in sorted(celulas, reverse=True)]
    return linhas


# ------------------------------------------------------------------ o que o extrato diz
def _num(v: str) -> float:
    return float(str(v).strip().replace(".", "").replace(",", "."))


def ler(dados: bytes) -> dict:
    """Data da custódia, caixinhas e bolsa. Levanta ValueError se não for o extrato ou se as somas não fecharem."""
    if not dados.startswith(b"%PDF"):
        raise ValueError(ERRO_FORMATO)
    data, caixinha, secao = "", "", ""
    caixinhas, bolsa, resumo = [], [], {}
    for ln in linhas_do_pdf(dados):
        junto = " ".join(ln)
        m = re.search(r"Custódia em:\s*(\d{2})/(\d{2})/(\d{4})", junto)
        if m:
            data = f"{m[3]}-{m[2]}-{m[1]}"
        if junto.startswith("Custódia em "):
            secao = junto[len("Custódia em "):]
        elif len(ln) == 1 and (m := re.match(r'Caixinha\s+["“](.+)["”]$', ln[0])):
            caixinha = m[1]
        elif len(ln) == 5 and all(_DINHEIRO.match(c) for c in ln[1:]) and ln[0] != "Total" and not secao:
            resumo[ln[0]] = _num(ln[1])
        elif secao == "Caixinhas" and caixinha and len(ln) >= 6 and all(_DINHEIRO.match(c) for c in ln[2:6]):
            caixinhas.append({"nome": caixinha, "tipo": ln[0].split()[0].upper(), "emissor": ln[1], "bruto": _num(ln[2]),
                              "ir": _num(ln[3]), "iof": _num(ln[4]), "liquido": _num(ln[5])})
        elif secao == "Bolsa de Valores" and len(ln) >= 4 and (m := re.search(r"\(([A-Z0-9]{5,7})\)", ln[1])):
            bolsa.append({"ticker": m[1], "quantidade": _num(ln[2]), "valor": _num(ln[3])})
    if not data or not resumo:
        raise ValueError(ERRO_FORMATO)
    for nome, itens, campo in (("Caixinhas", caixinhas, "bruto"), ("Bolsa de Valores", bolsa, "valor")):
        lido = sum(i[campo] for i in itens)
        if abs(lido - resumo.get(nome, 0.0)) > 0.02:
            raise ValueError(f"Li R$ {lido:.2f} em {nome}, mas o resumo do extrato diz R$ {resumo.get(nome, 0.0):.2f}. Nada foi importado.")
    return {"data": data, "caixinhas": caixinhas, "bolsa": bolsa,
            "nao_importado": sorted(k for k in resumo if k not in ("Caixinhas", "Bolsa de Valores", "Total geral"))}


def _codigo(tipo: str, nome: str) -> str:
    """Código estável da caixinha na carteira: sem acento e em maiúsculas, como o banco compara."""
    limpo = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().upper()
    return f"NU {tipo} {' '.join(re.sub(r'[^A-Z0-9]+', ' ', limpo).split())}".strip()


# ------------------------------------------------------------------ gravação
def importar_extrato_nubank(dados: bytes, confirmar: bool = False, aplicados: dict | None = None, db_path: str | None = None) -> dict:
    """Sem `confirmar`, só mostra o que mudaria. `aplicados` = {código: quanto a pessoa aplicou}, opcional."""
    try:
        r = ler(dados)
    except ValueError as e:
        return {"ok": False, "erro": str(e)}
    informado = {}
    for tk, v in (aplicados or {}).items():
        if str(v).strip():
            try:
                informado[tk] = _num(v) if isinstance(v, str) else float(v)
            except ValueError:
                return {"ok": False, "erro": f"Valor aplicado inválido: {v}"}
    somadas: dict[str, dict] = {}
    for c in r["caixinhas"]:
        if c["tipo"] not in ("RDB", "CDB"):
            r["nao_importado"].append(f'{c["tipo"]} na caixinha "{c["nome"]}"')
            continue
        tk = _codigo(c["tipo"], c["nome"])
        s = somadas.setdefault(tk, {"ticker": tk, "nome": c["nome"], "tipo": c["tipo"], "saldo": 0.0, "liquido": 0.0})
        s["saldo"] = round(s["saldo"] + c["bruto"], 2)
        s["liquido"] = round(s["liquido"] + c["liquido"], 2)
    with conectar(db_path) as conn:
        atuais = {a["ticker"]: dict(a) for a in conn.execute(
            "SELECT id, ticker, quantidade, preco_medio, saldo_data FROM ativos WHERE classe = 'renda_fixa'")}
        for tk, s in somadas.items():
            a = atuais.get(tk)
            if a and (a["saldo_data"] or "") > r["data"]:
                s["situacao"], s["aplicado"] = "extrato antigo", round(float(a["preco_medio"] or 0), 2)
                continue
            s["situacao"] = "atualiza" if a else "nova"
            custo = informado.get(tk, float(a["quantidade"] or 1) * float(a["preco_medio"] or 0) if a else s["saldo"])
            s["aplicado"] = round(custo, 2)
            if not confirmar:
                continue
            if a:
                conn.execute("UPDATE ativos SET quantidade = 1, preco_medio = ?, saldo_informado = ?, saldo_data = ? WHERE id = ?",
                             (s["aplicado"], s["saldo"], r["data"], a["id"]))
            else:
                conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, indexador, taxa_anual, exemplo, "
                             "criado_em, saldo_informado, saldo_data) VALUES (?, ?, 'renda_fixa', 'Renda Fixa Pós', 1, ?, 'CDI', 100, 0, ?, ?, ?)",
                             (tk, f'Caixinha "{s["nome"]}" ({s["tipo"]} Nubank)', s["aplicado"], agora_iso(), s["saldo"], r["data"]))
        if confirmar:   # o que está no livro agora o saldo lido já inclui; o que for lançado depois soma por cima
            ultimo = conn.execute("SELECT COALESCE(MAX(id), 0) FROM movimentacoes").fetchone()[0]
            for tk, s in somadas.items():
                if s["situacao"] != "extrato antigo":
                    conn.execute("UPDATE ativos SET saldo_ate_mov = ? WHERE classe = 'renda_fixa' AND ticker = ?", (ultimo, tk))
        sumidas = sorted(tk for tk, a in atuais.items() if tk.startswith("NU ") and a["saldo_data"] and tk not in somadas
                         and a["saldo_data"] <= r["data"])
        bolsa = []
        for b in r["bolsa"]:
            q = conn.execute("SELECT COALESCE(SUM(CASE tipo WHEN 'compra' THEN quantidade WHEN 'venda' THEN -quantidade ELSE 0 END), 0) "
                             "FROM movimentacoes WHERE ticker = ? AND UPPER(COALESCE(instituicao, '')) LIKE 'NU %'", (b["ticker"],)).fetchone()[0]
            q = round(float(q), 6)
            situacao = "confere" if abs(q - b["quantidade"]) < 1e-6 else ("fora do livro" if q == 0 else "diferente")
            bolsa.append({**b, "no_livro": q, "situacao": situacao})
    if confirmar:
        try:
            import vivo
            vivo.invalidar()
        except Exception:
            pass
    return {"ok": True, "gravado": bool(confirmar), "data": r["data"], "caixinhas": list(somadas.values()), "bolsa": bolsa,
            "sumidas": sumidas, "nao_importado": r["nao_importado"]}


def importar_extrato_nubank_base64(conteudo: str, confirmar: bool = False, aplicados: dict | None = None) -> dict:
    try:
        dados = base64.b64decode(conteudo.split(",", 1)[-1], validate=False)
    except (ValueError, TypeError):
        return {"ok": False, "erro": ERRO_FORMATO}
    return importar_extrato_nubank(dados, confirmar=confirmar, aplicados=aplicados)
