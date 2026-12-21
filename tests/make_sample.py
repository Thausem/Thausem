"""Gera vídeos sintéticos "tipo gameplay" com eventos em tempos conhecidos.

Cada abate = entrada nova no kill feed (caixa escura com "texto" e contorno
vermelho fino quando o abate é seu) + tiro no áudio + flick na tela. O fundo
tem uma grade em movimento (bordas mudando como um mapa de jogo).

    python tests/make_sample.py saida.mp4 [duracao] [tempos...]
"""

from __future__ import annotations

import subprocess
import sys

DEFAULT_KILLS = [12.0, 30.0, 31.6, 36.0, 55.0, 70.0]


def make_sample(path: str, duration: float = 90.0, kills: list[float] | None = None,
                size: str = "640x360", own: bool = True, voice: list[tuple[float, str]] | None = None,
                grey: list[tuple[float, float]] | None = None, fps: int = 30,
                mic_left_only: bool = False) -> list[float]:
    kills = list(kills or DEFAULT_KILLS)
    w, h = (int(x) for x in size.split("x"))
    fx = int(w * 0.76)
    fw, fh = int(w * 0.22), max(8, int(h * 0.045))
    t_border = max(1, h // 300)
    filters = ["noise=alls=5:allf=t",
               f"drawgrid=width={w // 8}:height={h // 5}:thickness=2:color=gray@0.35:x='mod(t*25,{w // 8})'"]
    for i, t in enumerate(kills):
        y = int(h * 0.07) + (i % 4) * (fh + 4)
        en = f"between(t,{t},{t + 5})"
        filters.append(f"drawbox=x={fx}:y={y}:w={fw}:h={fh}:color=black@0.55:t=fill:enable='{en}'")
        for j in range(4):  # "texto" do feed
            filters.append(f"drawbox=x={fx + 6 + j * (fw // 5)}:y={y + fh // 4}:w={fw // 7}:h={fh // 2}"
                           f":color=white@0.95:t=fill:enable='{en}'")
        if own:
            filters.append(f"drawbox=x={fx}:y={y}:w={fw}:h={fh}:color=red@1:t={t_border}:enable='{en}'")
        filters.append(f"drawbox=x='{w}*(t-{t - 0.3})/0.5':y={int(h * 0.35)}:w={int(w * 0.25)}:"
                       f"h={int(h * 0.3)}:color=white@0.9:t=fill:enable='between(t,{t - 0.3},{t + 0.2})'")
    for s, e in grey or []:
        filters.append(f"hue=s=0:enable='between(t,{s},{e})'")
    vf = ",".join(filters)
    burst = "+".join(f"between(t,{t},{t + 0.25})" for t in kills) or "0"
    aexpr = f"0.03*(random(0)-0.5)+0.9*(random(1)-0.5)*({burst})"
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "lavfi", "-i", f"color=c=0x3a4a5a:s={size}:r={fps}:d={duration}",
           "-f", "lavfi", "-i", f"aevalsrc='{aexpr}|{aexpr}':s=48000:d={duration}"]
    maps = ["-map", "0:v", "-map", "1:a"]
    fc = f"[0:v]{vf}[v]"
    if voice:
        parts = []
        for k, (t, text) in enumerate(voice):
            cmd += ["-f", "lavfi", "-i", f"flite=text='{text}':voice=slt"]
            parts.append(f"[{2 + k}:a]aresample=48000,adelay={int(t * 1000)}:all=1,apad=whole_dur={duration}[vo{k}]")
        fc += ";" + ";".join(parts) + ";" + "".join(f"[vo{k}]" for k in range(len(voice)))
        fc += f"amix=inputs={len(voice)}:normalize=0:duration=longest,atrim=0:{duration}"
        fc += ",pan=stereo|c0=c0|c1=0*c0[voice]" if mic_left_only else ",pan=stereo|c0=c0|c1=c0[voice]"
        maps = ["-map", "[v]", "-map", "1:a", "-map", "[voice]"]
    else:
        maps = ["-map", "[v]", "-map", "1:a"]
    cmd += ["-filter_complex", fc, *maps, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-t", str(duration),
            "-metadata:s:a:0", "title=Jogo", "-metadata:s:a:0", "handler_name=Jogo", path]
    if voice:  # MP4 guarda o nome da faixa em handler_name
        cmd[-1:-1] = ["-metadata:s:a:1", "title=Microfone", "-metadata:s:a:1", "handler_name=Microfone"]
    subprocess.run(cmd, check=True)
    return kills


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "sample_cs2.mp4"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 90.0
    ks = [float(x) for x in sys.argv[3:]] or None
    print(make_sample(out, dur, ks))
