#!/usr/bin/env python3
"""Build the 1080p national walkthrough from captured Beijing review frames."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
SCENES = ROOT / "03_文档与答辩" / "制作素材" / "演示分镜.json"
OUTPUT = ROOT / "01_国赛提交" / "HouseMind_AI_国赛演示_1080p.mp4"
WIDTH, HEIGHT, FPS = 1920, 1080, 24
FONT_PATH = Path(os.environ.get("HOUSEMIND_DEMO_FONT", "/System/Library/Fonts/Hiragino Sans GB.ttc"))
DARK = "#0f2840"
SUBTLE = "#526980"
INK = "#173048"
PAPER = "#eaf1f8"


def font(size: int, weight: int = 0) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_PATH), size, index=weight)


def label(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, size: int, color: str, *, bold: bool = False) -> None:
    draw.text((x, y), text, font=font(size, int(bold)), fill=color, anchor="lt")


def poster(scene: dict, screenshot: Path | None, dest: Path, number: int, total: int) -> None:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), PAPER if screenshot else DARK)
    draw = ImageDraw.Draw(canvas)
    if screenshot:
        draw.rectangle((0, 0, WIDTH, 108), fill=DARK)
        label(draw, 60, 21, "HOUSEMIND AI", 22, "#cfe4fa", bold=True)
        label(draw, 60, 56, scene["title"], 38, "#ffffff", bold=True)
        label(draw, WIDTH - 180, 44, f"{number:02d} / {total:02d}", 24, "#cfe4fa", bold=True)

        with Image.open(screenshot) as source:
            content = source.crop((0, 0, source.width, scene.get("frame_bottom", source.height)))
            content = ImageOps.contain(content.convert("RGB"), (1776, 810), Image.Resampling.LANCZOS)
        x = (WIDTH - content.width) // 2
        y = 125 + (810 - content.height) // 2
        draw.rounded_rectangle((x - 9, y - 9, x + content.width + 9, y + content.height + 9), radius=16, fill="#cddae8")
        canvas.paste(content, (x, y))
        draw.rounded_rectangle((72, 965, WIDTH - 72, 1026), radius=15, fill="#ffffff")
        label(draw, 99, 981, scene["caption"], 30, INK, bold=True)
        label(draw, 74, 1040, "北京评审版 · 真实运行界面 · 普通话合成旁白", 19, SUBTLE)
    else:
        draw.rectangle((110, 108, 170, 118), fill="#83b7e9")
        label(draw, 110, 146, "全国高校 AI Web 开发挑战赛", 35, "#d3e7f8", bold=True)
        label(draw, 105, 324, "HouseMind AI", 105, "#ffffff", bold=True)
        label(draw, 111, 507, scene["title"], 72, "#ffffff", bold=True)
        draw.rectangle((112, 685, WIDTH - 112, 688), fill="#4c7595")
        label(draw, 112, 725, scene["caption"], 40, "#d3e7f8")
        label(draw, 112, 963, "运行界面剪辑演示  /  北京历史案例  /  普通话", 29, "#adc9e0")
    canvas.save(dest, optimize=False)


def run(*argv: str) -> None:
    subprocess.run(argv, check=True)


def synthesize(narration: str, directory: Path, index: int, voice: str, rate: int) -> tuple[Path, list[tuple[str, float]]]:
    script = directory / "sentence.txt"
    aiff = directory / "sentence.aiff"
    pcm = directory / "sentence.wav"
    voiceover = directory / f"speech-{index}.wav"
    alignment = []
    with wave.open(str(voiceover), "wb") as output:
        output.setparams((1, 2, 48_000, 0, "NONE", "not compressed"))
        for sentence in re.findall(r"[^。！？；]+[。！？；]?", narration):
            script.write_text(sentence, encoding="utf-8")
            run("say", "-v", voice, "-r", str(rate), "-f", str(script), "-o", str(aiff))
            run("afconvert", "-f", "WAVE", "-d", "LEI16@48000", str(aiff), str(pcm))
            with wave.open(str(pcm), "rb") as samples:
                alignment.append((sentence, samples.getnframes() / samples.getframerate()))
                output.writeframes(samples.readframes(samples.getnframes()))
    return voiceover, alignment


def timecode(seconds: float) -> str:
    ms = round(seconds * 1000)
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    seconds, ms = divmod(ms, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def subtitle_entries(audio: list[tuple[Path, list[tuple[str, float]]]], gap: float) -> str:
    rows: list[str] = []
    start = 0.0
    index = 1
    for _, sentences in audio:
        for sentence, duration in sentences:
            rows.extend((str(index), f"{timecode(start)} --> {timecode(start + duration)}", sentence, ""))
            index += 1
            start += duration
        start += gap
    return "\n".join(rows)


def chapter_entries(scenes: list[dict], lengths: list[float], gap: float) -> str:
    rows = [";FFMETADATA1"]
    start = 0.0
    for scene, length in zip(scenes, lengths, strict=True):
        end = start + length + gap
        rows.extend(("[CHAPTER]", "TIMEBASE=1/1000", f"START={round(start * 1000)}", f"END={round(end * 1000)}", f"title={scene['title']}"))
        start = end
    return "\n".join(rows) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=Path, default=ROOT / ".local" / "frames")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--voice", default="Tingting")
    parser.add_argument("--rate", type=int, default=183)
    parser.add_argument("--duration-only", action="store_true")
    args = parser.parse_args()

    scenes = json.loads(SCENES.read_text(encoding="utf-8"))
    if not (shutil.which("say") and shutil.which("afconvert")):
        raise SystemExit("Requires locally available macOS say and afconvert.")
    if not args.duration_only:
        for scene in scenes[1:-1]:
            for step in scene.get("steps", [scene["id"]]):
                frame = args.frames / f"{step}.png"
                if not frame.is_file():
                    raise SystemExit(f"Missing actual UI capture: {frame}")
        if not FONT_PATH.is_file():
            raise SystemExit("Set HOUSEMIND_DEMO_FONT to an installed font with Simplified Chinese glyphs.")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    gap = 0.62
    with tempfile.TemporaryDirectory(prefix="housemind-nationals-") as temp:
        work = Path(temp)
        audio = [synthesize(scene["narration"], work, i, args.voice, args.rate) for i, scene in enumerate(scenes)]
        lengths = [sum(duration for _, duration in alignment) for _, alignment in audio]
        duration = sum(lengths) + gap * len(scenes)
        print(f"Mandarin narration {sum(lengths):.2f}s; video target {duration:.2f}s", flush=True)
        if not 300 <= duration <= 480:
            raise SystemExit("Video must stay within the competition's 5–8 minute target. Adjust --rate or narration.")
        if args.duration_only:
            return

        clips: list[Path] = []
        for index, (scene, (speech, _), spoken) in enumerate(zip(scenes, audio, lengths, strict=True)):
            clip = work / f"scene-{index}.mp4"
            steps = scene.get("steps", [scene["id"]])
            for step_index, step in enumerate(steps):
                shot = args.frames / f"{step}.png" if index not in {0, len(scenes) - 1} else None
                poster(scene, shot, work / f"scene-{index}-{step_index}.png", index + 1, len(scenes))
            frames = round((spoken + gap) * FPS)
            run(
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-framerate", f"{len(steps) * FPS}/{frames}", "-i", str(work / f"scene-{index}-%d.png"),
                "-i", str(speech),
                "-t", f"{spoken + gap:.5f}", "-map", "0:v:0", "-map", "1:a:0",
                "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
                "-crf", "22", "-threads", "4",
                "-af", f"volume=1.2,alimiter=limit=0.9,apad=pad_dur={gap + 0.08:.2f}",
                "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000", str(clip),
            )
            clips.append(clip)
            print(f"encoded {scene['id']}: {spoken + gap:.2f}s", flush=True)

        concat = work / "clips.txt"
        concat.write_text("\n".join(f"file '{clip.name}'" for clip in clips) + "\n", encoding="utf-8")
        srt = work / "narration.srt"
        srt.write_text(subtitle_entries(audio, gap), encoding="utf-8")
        chapters = work / "chapters.txt"
        chapters.write_text(chapter_entries(scenes, lengths, gap), encoding="utf-8")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        run(
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat), "-i", str(srt), "-f", "ffmetadata", "-i", str(chapters),
            "-map", "0:v:0", "-map", "0:a:0", "-map", "1:s:0",
            "-map_chapters", "2",
            "-c", "copy", "-c:s", "mov_text", "-metadata:s:a:0", "language=zho",
            "-metadata:s:s:0", "language=zho", "-disposition:s:0", "0", "-movie_timescale", "1000",
            "-movflags", "+faststart",
            "-metadata", "title=HouseMind AI 国赛演示 · 北京首购房源证据核验", str(args.output),
        )
        print(args.output.resolve(), flush=True)


if __name__ == "__main__":
    main()
