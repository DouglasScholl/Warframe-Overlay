"""Mede o OCR em imagens salvas (prints do jogo) e mostra o que foi lido.

Uso:
    python tools/ocr_bench.py print1.png print2.png [--region x,y,w,h] [--runs 5]

--region recorta a imagem em frações (0 a 1) antes do OCR, como o overlay fará.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import FULL_SCREEN, Region  # noqa: E402
from core.game_window import Rect  # noqa: E402
from core.ocr import OcrEngine, Preprocess, preprocess  # noqa: E402
from core.screen import region_to_pixels  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--region", default=None, help="x,y,w,h em frações (0 a 1)")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--scale", type=float, default=Preprocess().scale)
    parser.add_argument("--contrast", type=float, default=Preprocess().contrast)
    args = parser.parse_args()

    region = Region(*map(float, args.region.split(","))) if args.region else FULL_SCREEN
    settings = Preprocess(scale=args.scale, contrast=args.contrast)

    t0 = time.perf_counter()
    engine = OcrEngine(settings)
    print(f"carga dos modelos: {(time.perf_counter() - t0) * 1000:.0f} ms")

    for path in args.images:
        full = cv2.imread(str(path))
        if full is None:
            print(f"{path}: não consegui abrir")
            continue
        height, width = full.shape[:2]
        area = region_to_pixels(region, Rect(0, 0, width, height))
        image = full[area.top : area.top + area.height, area.left : area.left + area.width]

        pre_ms, ocr_ms, lines = [], [], []
        for _ in range(args.runs):
            t1 = time.perf_counter()
            prepared = preprocess(image, settings)
            t2 = time.perf_counter()
            lines = engine.read_preprocessed(prepared)
            t3 = time.perf_counter()
            pre_ms.append((t2 - t1) * 1000)
            ocr_ms.append((t3 - t2) * 1000)

        print(f"\n{path} ({width}x{height}, recorte {area.width}x{area.height})")
        print(
            f"  pré-processamento: {statistics.median(pre_ms):.1f} ms | "
            f"OCR: {statistics.median(ocr_ms):.0f} ms (mediana de {args.runs})"
        )
        for line in lines:
            box = line.box
            print(f"  [{box.left:4d},{box.top:4d} {box.width:4d}x{box.height:3d}] {line.score:.2f}  {line.text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
