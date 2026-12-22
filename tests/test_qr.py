"""O QR do celular é lido pelo leitor de QR do próprio macOS."""
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import qr  # noqa: E402

LEITOR = """ObjC.import("CoreImage");
function run(a) {
  const img = $.CIImage.imageWithContentsOfURL($.NSURL.fileURLWithPath(a[0]));
  const d = $.CIDetector.detectorOfTypeContextOptions($("CIDetectorTypeQRCode"), $(), $());
  const f = d.featuresInImage(img);
  return f.count ? ObjC.unwrap(f.objectAtIndex(0).messageString) : "";
}"""


def png(m, escala=8):
    q = [[False] * (len(m) + 8)] * 4 + [[False] * 4 + l + [False] * 4 for l in m] + [[False] * (len(m) + 8)] * 4
    bruto = b"".join((b"\0" + bytes(0 if p else 255 for p in l for _ in range(escala))) * escala for l in q)
    lado = len(q) * escala
    bloco = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 8, 0, 0, 0, 0)) + bloco(b"IDAT", zlib.compress(bruto)) + bloco(b"IEND", b"")


class Qr(unittest.TestCase):
    TEXTOS = ("http://10.0.0.2:80", "http://172.16.0.35:8765", "http://192.168.100.200:8765/#/planejamento", "x" * 100)

    def test_tamanho_cresce_com_o_texto_e_tem_limite(self):
        self.assertEqual([len(qr.matriz("x" * n)) for n in (5, 30, 50, 100)], [21, 25, 29, 37])
        self.assertRaises(ValueError, qr.matriz, "x" * 200)

    def test_svg_tem_a_margem_branca(self):
        self.assertIn('viewBox="0 0 33 33"', qr.svg("http://172.16.0.35:8765"))

    @unittest.skipUnless(sys.platform == "darwin", "usa o leitor de QR do macOS")
    def test_o_leitor_do_mac_le_o_que_foi_escrito(self):
        with tempfile.TemporaryDirectory() as d:
            leitor = Path(d) / "ler.js"
            leitor.write_text(LEITOR)
            for texto in self.TEXTOS:
                img = Path(d) / "qr.png"
                img.write_bytes(png(qr.matriz(texto)))
                saida = subprocess.run(["osascript", "-l", "JavaScript", str(leitor), str(img)], capture_output=True, text=True, timeout=30)
                self.assertEqual(saida.stdout.strip(), texto, saida.stderr)


if __name__ == "__main__":
    unittest.main()
