"""Build a 9:16 Reel (mp4) from the three carousel slides + a royalty-free audio track.

Slow zoom on each slide, soft cross-fades, audio faded in/out. Needs ffmpeg.
Audio comes from assets/audio/*.m4a|mp3 (original tracks shipped; drop in licensed ones any time).
"""
import glob
import random
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIO_DIR = ROOT / "assets" / "audio"
SLIDE_SECONDS = [4.5, 4.5, 5.0]
# E1 challenger: full-bleed hook card, then slides 2 and 3, stretched so BOTH arms last exactly 13.0 s
# (average watch time in seconds would otherwise favour the longer video).
KINETIC_SECONDS = [2.8, 5.35, 5.85]
PUNCH_FRAMES = 18              # ease-out zoom from 1.10x to 1.0x over the first 0.6 s: motion from frame 0
PUNCH = 0.10                   # 1.10x keeps the 72 px text margin on screen at frame 0
FADE = 0.5
FPS = 30


def pick_track(rng=None):
    tracks = sorted(glob.glob(str(AUDIO_DIR / "*.m4a")) + glob.glob(str(AUDIO_DIR / "*.mp3")))
    if not tracks:
        return None
    return (rng or random).choice(tracks)


def _kinetic_filter(i, d):
    """Full-bleed 9:16 card: fast ease-out zoom punch, then a slow push. Upscaled first so the zoom stays sharp."""
    frames = int((d + FADE) * FPS)
    z = f"1+{PUNCH}*pow(max(0,1-on/{PUNCH_FRAMES}),3)+0.0005*on"
    return (f"[{i}:v]scale=2160:3840,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s=1080x1920:fps={FPS},format=yuv420p,setsar=1,fps={FPS},settb=1/{FPS}[v{i}]")


def build_reel(slide_paths, out_path, track=None, opening="slide_zoom", hook_card=None):
    """Returns (out_path, track_used). opening="kinetic_hook" with a hook_card image replaces the first slide
    by the full-bleed animated card (E1 challenger)."""
    track = track or pick_track()
    kinetic = opening == "kinetic_hook" and hook_card is not None
    if kinetic:
        slide_paths = [hook_card] + list(slide_paths[1:])
        durs = KINETIC_SECONDS[:len(slide_paths)]
    else:
        durs = SLIDE_SECONDS[:len(slide_paths)]
    n = len(slide_paths)
    total = sum(durs) - FADE * (n - 1)
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for p, d in zip(slide_paths, durs):
        cmd += ["-loop", "1", "-t", f"{d + FADE}", "-i", str(p)]
    if track:
        cmd += ["-stream_loop", "-1", "-i", str(track)]
    f = []
    for i, d in enumerate(durs):
        if kinetic and i == 0:
            f.append(_kinetic_filter(i, d))
            continue
        frames = int((d + FADE) * FPS)
        # blurred copy of the slide fills the 9:16 canvas; the sharp slide zooms slowly on top
        f.append(
            f"[{i}:v]split[a{i}][b{i}];"
            f"[a{i}]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=60:6,eq=brightness=0.03,format=yuv420p[bg{i}];"
            f"[b{i}]scale=1440:1800,zoompan=z='min(1.0+0.0007*on,1.07)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s=1080x1350:fps={FPS},format=yuv420p[fg{i}];"
            f"[bg{i}][fg{i}]overlay=0:(H-h)/2-60,setsar=1,fps={FPS},settb=1/{FPS}[v{i}]"
        )
    last, offset = "v0", 0.0
    for i in range(1, n):
        offset += durs[i - 1] - FADE
        f.append(f"[{last}][v{i}]xfade=transition=fade:duration={FADE}:offset={offset:.2f}[x{i}]")
        last = f"x{i}"
    maps = ["-map", f"[{last}]"]
    if track:
        f.append(f"[{n}:a]atrim=0:{total:.2f},afade=t=in:d=0.5,afade=t=out:st={total - 1.5:.2f}:d=1.5[a]")
        maps += ["-map", "[a]"]
    cmd += ["-filter_complex", ";".join(f)] + maps
    cmd += ["-t", f"{total:.2f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if track:
        cmd += ["-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd.append(str(out_path))
    subprocess.run(cmd, check=True)
    return str(out_path), (Path(track).name if track else None)
