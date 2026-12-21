"""Gera um vídeo sintético "tipo CS2" com abates em tempos conhecidos.

Cada abate = caixa vermelha no kill feed (canto superior direito) por 3 s +
estampido no áudio + um "flick" (movimento forte) na tela.

    python tests/make_sample.py saida.mp4 [duracao] [tempos...]
"""

from __future__ import annotations

import subprocess
import sys

DEFAULT_KILLS = [12.0, 30.0, 31.6, 55.0, 70.0]


def make_sample(path: str, duration: float = 90.0, kills: list[float] | None = None,
                size: str = "640x360") -> list[float]:
    kills = kills or DEFAULT_KILLS
    w, h = (int(x) for x in size.split("x"))
    boxes = []
    for i, t in enumerate(kills):
        y = int(h * 0.07) + (i % 3) * int(h * 0.05)
        boxes.append(
            f"drawbox=x={int(w * 0.76)}:y={y}:w={int(w * 0.22)}:h={int(h * 0.04)}:color=red@1:t=fill"
            f":enable='between(t,{t},{t + 3})'"
        )
        # Flick: um bloco claro atravessando o centro rapidamente.
        boxes.append(
            f"drawbox=x='{w}*(t-{t - 0.3})/0.5':y={int(h * 0.35)}:w={int(w * 0.25)}:h={int(h * 0.3)}"
            f":color=white@0.9:t=fill:enable='between(t,{t - 0.3},{t + 0.2})'"
        )
    vf = ",".join(["noise=alls=6:allf=t"] + boxes)
    burst = "+".join(f"between(t,{t},{t + 0.25})" for t in kills)
    aexpr = f"0.02*(random(0)-0.5)+0.9*(random(1)-0.5)*({burst})"
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", f"color=c=0x3a4a5a:s={size}:r=30:d={duration}",
        "-f", "lavfi", "-i", f"aevalsrc='{aexpr}':s=44100:d={duration}",
        "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", path,
    ]
    subprocess.run(cmd, check=True)
    return kills


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "sample_cs2.mp4"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 90.0
    ks = [float(x) for x in sys.argv[3:]] or None
    print(make_sample(out, dur, ks))
