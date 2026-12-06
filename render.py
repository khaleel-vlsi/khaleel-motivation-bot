import os, re, glob, json, textwrap
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
Image.ANTIALIAS = Image.LANCZOS
from moviepy.editor import (
    VideoFileClip, AudioFileClip, ImageClip,
    CompositeVideoClip, CompositeAudioClip, concatenate_videoclips
)

meta = json.load(open("video_meta.json", encoding="utf-8"))
is_short = (meta.get("mode", "short") == "short")
W, H = (720, 1280) if is_short else (1280, 720)
script_text = meta["script"]

FONT_FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
if not os.path.exists(FONT_FALLBACK):
    FONT_FALLBACK = None

FONT_MAIN = None
for candidate in [
    "/usr/share/fonts/truetype/noto/NotoSansTelugu-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansTelugu-Bold.ttf"
]:
    if os.path.exists(candidate):
        FONT_MAIN = candidate
        break
if not FONT_MAIN:
    FONT_MAIN = FONT_FALLBACK

voice_audio = AudioFileClip("voice.mp3")
target_duration = min(voice_audio.duration, meta.get("max_clip_sec", 50.0)) if is_short else voice_audio.duration
voice_audio = voice_audio.subclip(0, target_duration)
final_audio = CompositeAudioClip([voice_audio.volumex(1.18), AudioFileClip("bgm_ready.wav")])

clip_files = sorted(glob.glob("clip_*.mp4"), key=lambda x: int(re.search(r'(\d+)', x).group(1)))
cut_limit = 2.6 if is_short else 6.5
clips = []
for vf in clip_files:
    try:
        rc = VideoFileClip(vf).without_audio()
        rc = rc.subclip(0, min(rc.duration, cut_limit))
        rc = rc.resize(height=H).crop(x_center=rc.w / 2, width=W, height=H) if is_short else rc.resize((W, H))
        clips.append(rc)
    except Exception:
        continue

base_video = concatenate_videoclips(clips, method="compose").subclip(0, target_duration)

def fmt_srt(sec):
    h, m, s = int(sec // 3600), int((sec % 3600) // 60), int(sec % 60)
    ms = int((sec - int(sec)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

raw_phrases = [p.strip() for p in re.split(r'(?<=[.!?,;])\s+', script_text) if p.strip()]
phrases = [" ".join(p.split()[i:i+5]) for p in raw_phrases for i in range(0, len(p.split()), 5)]
total_chars = max(sum(len(p) for p in phrases), 1)

sub_clips = [base_video]
if is_short:
    top_banner = Image.new("RGBA", (W, 95), (180, 95, 10, 235))
    bd = ImageDraw.Draw(top_banner)
    font_top = ImageFont.truetype(FONT_MAIN, 38) if FONT_MAIN else ImageFont.load_default(size=38)
    bd.text((W // 2, 47), meta.get("top_badge", "MINDSET SHIFT").upper(), fill=(255, 255, 255, 255), font=font_top, anchor="mm")
    top_banner.save("top_banner.png")
    sub_clips.append(ImageClip("top_banner.png").set_start(0).set_duration(target_duration).set_position(("center", 80)))

font_sub = ImageFont.truetype(FONT_MAIN, 44) if FONT_MAIN else ImageFont.load_default(size=44)
y_sub, box_h, cur_s = (860, 155, 0.0) if is_short else (550, 145, 0.0)

with open("captions.srt", "w", encoding="utf-8") as srt_out:
    for idx, phrase in enumerate(phrases, 1):
        dur = target_duration * (len(phrase) / total_chars)
        end_s = min(cur_s + dur, target_duration)
        if end_s - cur_s < 0.25:
            continue
        srt_out.write(f"{idx}\n{fmt_srt(cur_s)} --> {fmt_srt(end_s)}\n{phrase}\n\n")
        wrapped = "\n".join(textwrap.wrap(phrase, width=22 if is_short else 42)[:2])
        cap_img = Image.new("RGBA", (W, box_h), (0, 0, 0, 200))
        d = ImageDraw.Draw(cap_img)
        d.multiline_text((W // 2, box_h // 2), wrapped, fill=(255, 235, 55, 255), font=font_sub, anchor="mm", align="center", stroke_width=3, stroke_fill=(0, 0, 0, 255))
        cap_path = f"sub_{idx}.png"
        cap_img.save(cap_path)
        sub_clips.append(ImageClip(cap_path).set_start(cur_s).set_duration(end_s - cur_s).set_position(("center", y_sub)))
        cur_s = end_s

print(f"3. Rendering video with {len(sub_clips) - 1} Telugu & English overlays...", flush=True)
final_video = CompositeVideoClip(sub_clips).set_audio(final_audio)
final_video.write_videofile("youtube_ready_video.mp4", fps=24, codec="libx264", audio_codec="aac", logger=None)
print("4. Video rendered cleanly! Handing off to upload.py...", flush=True)

if not is_short:
    base_video.save_frame("frame_bg.png", t=min(2.0, target_duration / 2.0))
    thumb_bg = ImageEnhance.Color(ImageEnhance.Contrast(Image.open("frame_bg.png").convert("RGB").resize((1280, 720))).enhance(1.35)).enhance(1.25)
    grad = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(grad)
    for x in range(1280):
        g_draw.line([(x, 0), (x, 720)], fill=(12, 10, 22, int(max(35, 225 - (x / 1280.0) * 190))))
    comp = Image.alpha_composite(thumb_bg.convert("RGBA"), grad).convert("RGB")
    draw = ImageDraw.Draw(comp)
    draw.rectangle((0, 0, 22, 720), fill=(245, 165, 20))
    font_thumb = ImageFont.truetype(FONT_MAIN, 84) if FONT_MAIN else ImageFont.load_default(size=84)
    words = meta.get("thumb_text", "RISE AGAIN").upper().split()
    lines = [" ".join(words[i:i+2]) for i in range(0, len(words), 2)][:3]
    colors = [(255, 255, 255), (255, 220, 50), (255, 130, 50)]
    for idx_l, line in enumerate(lines):
        draw.text((75, 165 + idx_l * 155), line, fill=colors[idx_l % 3], font=font_thumb, anchor="lm", stroke_width=4, stroke_fill=(0, 0, 0))
    comp.save("thumbnail.jpg", quality=95)
