"""QR code do endereço do celular, sem biblioteca: modo byte, correção L, versões 1 a 5 (até 106 caracteres)."""
from __future__ import annotations

_DADOS = (19, 34, 55, 80, 108)    # palavras de dados por versão (um bloco só em todas)
_CORRECAO = (7, 10, 15, 20, 26)


def _mult(a: int, b: int) -> int:
    r = 0
    for i in range(7, -1, -1):
        r = (r << 1) ^ ((r >> 7) * 0x11D)
        r ^= ((b >> i) & 1) * a
    return r


def _reed_solomon(dados: list[int], n: int) -> list[int]:
    divisor, raiz = [0] * (n - 1) + [1], 1
    for _ in range(n):
        for j in range(n):
            divisor[j] = _mult(divisor[j], raiz) ^ (divisor[j + 1] if j + 1 < n else 0)
        raiz = _mult(raiz, 2)
    resto = [0] * n
    for b in dados:
        fator = b ^ resto.pop(0)
        resto.append(0)
        resto = [r ^ _mult(d, fator) for r, d in zip(resto, divisor)]
    return resto


def matriz(texto: str) -> list[list[bool]]:
    """Linhas do QR (True = quadrado escuro), sem a margem branca."""
    bytes_ = texto.encode("utf-8")
    versao = next((v for v in range(1, 6) if len(bytes_) <= _DADOS[v - 1] - 2), None)
    if versao is None:
        raise ValueError("Texto longo demais para o QR.")
    capacidade = _DADOS[versao - 1] * 8
    bits = "0100" + f"{len(bytes_):08b}" + "".join(f"{b:08b}" for b in bytes_)
    bits += "0" * min(4, capacidade - len(bits))
    bits += "0" * (-len(bits) % 8)
    dados = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    dados += [(0xEC, 0x11)[i % 2] for i in range(_DADOS[versao - 1] - len(dados))]
    fluxo = "".join(f"{b:08b}" for b in dados + _reed_solomon(dados, _CORRECAO[versao - 1]))

    n = 4 * versao + 17
    m = [[False] * n for _ in range(n)]
    fixo = [[False] * n for _ in range(n)]

    def por(x, y, escuro):
        if 0 <= x < n and 0 <= y < n:
            m[y][x], fixo[y][x] = bool(escuro), True

    for i in range(n):                       # linhas de sincronismo
        por(6, i, i % 2 == 0)
        por(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):   # os três cantos, com a faixa branca em volta
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                por(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    if versao > 1:
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                por(n - 7 + dx, n - 7 + dy, max(abs(dx), abs(dy)) != 1)
    # formato: correção L (01) e máscara 0
    f = 0b01 << 3
    resto = f
    for _ in range(10):
        resto = (resto << 1) ^ ((resto >> 9) * 0x537)
    f = ((f << 10) | resto) ^ 0x5412
    bit = lambda i: (f >> i) & 1
    for i in range(6):
        por(8, i, bit(i))
    por(8, 7, bit(6))
    por(8, 8, bit(7))
    por(7, 8, bit(8))
    for i in range(9, 15):
        por(14 - i, 8, bit(i))
    for i in range(8):
        por(n - 1 - i, 8, bit(i))
    for i in range(8, 15):
        por(8, n - 15 + i, bit(i))
    por(8, n - 8, True)

    k, direita = 0, n - 1
    while direita >= 1:                      # os dados sobem e descem de duas em duas colunas
        if direita == 6:
            direita = 5
        for vert in range(n):
            for j in (0, 1):
                x = direita - j
                y = n - 1 - vert if (direita + 1) & 2 == 0 else vert
                if not fixo[y][x]:
                    escuro = k < len(fluxo) and fluxo[k] == "1"
                    m[y][x] = escuro ^ ((x + y) % 2 == 0)
                    k += 1
        direita -= 2
    return m


def svg(texto: str) -> str:
    m = matriz(texto)
    lado = len(m) + 8                        # 4 quadrados de margem, que o leitor exige
    caminho = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y, linha in enumerate(m) for x, escuro in enumerate(linha) if escuro)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {lado} {lado}" shape-rendering="crispEdges" role="img" '
            f'aria-label="QR code para abrir no celular"><rect width="{lado}" height="{lado}" fill="#fff"/><path d="{caminho}" fill="#000"/></svg>')
