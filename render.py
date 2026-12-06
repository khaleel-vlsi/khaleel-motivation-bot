import os, re, glob, json, textwrap
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageOps
Image.ANTIALIAS = Image.LANCZOS
from moviepy.editor import (
    VideoFileClip, AudioFileClip, ImageClip, ColorClip,
    CompositeVideoClip, CompositeAudioClip, concatenate_videoclips
)

meta = json.load(open("video_meta.json", encoding="utf-8"))
is_short = (meta.get("mode", "short") == "short")
W, H = (720, 1280) if is_short else (1280, 720)
script_text = meta["script"]

FONT_ENG_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_TEL_PATH = next((p for p in [
    "/usr/share/fonts/truetype/noto/NotoSansTelugu-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansTelugu-Bold.ttf"
] if os.path.exists(p)), FONT_ENG_PATH)

def is_telugu_char(ch):
    return "\u0c00" <= ch <= "\u0c7f"

def split_script_runs(text):
    if not text:
        return []
    runs, cur_tel, buf = [], is_telugu_char(text[0]), text[0]
    for ch in text[1:]:
        tel = is_telugu_char(ch)
        if tel == cur_tel or ch.isspace():
            buf += ch
        else:
            runs.append((buf, cur_tel))
            buf, cur_tel = ch, tel
    runs.append((buf, cur_tel))
    return runs

def draw_mixed_multiline(draw, center_xy, text, size, fill, anchor="mm", align="center", stroke_width=3, stroke_fill=(0, 0, 0, 255)):
    f_eng = ImageFont.truetype(FONT_ENG_PATH, size) if os.path.exists(FONT_ENG_PATH) else ImageFont.load_default(size=size)
    f_tel = ImageFont.truetype(FONT_TEL_PATH, size) if os.path.exists(FONT_TEL_PATH) else f_eng
    lines = text.split("\n")
    line_h = int(size * 1.28)
    cx, cy = center_xy
    start_y = cy - (line_h * len(lines)) / 2.0 + line_h / 2.0 if anchor.endswith("m") else cy
    for idx_l, line in enumerate(lines):
        runs = split_script_runs(line)
        widths = [draw.textlength(seg, font=(f_tel if is_t else f_eng)) for seg, is_t in runs]
        x = (cx - sum(widths) / 2.0) if anchor.startswith("m") else cx
        y = start_y + idx_l * line_h
        for (seg, is_t), w in zip(runs, widths):
            draw.text((x, y), seg, fill=fill, font=(f_tel if is_t else f_eng), anchor="lm", stroke_width=stroke_width, stroke_fill=stroke_fill)
            x += w

def build_ken_burns_photo_clip(img_path, duration_sec):
    raw = Image.open(img_path).convert("RGB")
    bg = ImageEnhance.Brightness(ImageOps.fit(raw, (W, H), method=Image.LANCZOS)).enhance(0.25)
    fg_box = (int(W * 0.86), int(H * 0.56)) if is_short else (int(W * 0.62), int(H * 0.86))
    fg = ImageEnhance.Contrast(ImageOps.contain(raw, fg_box, method=Image.LANCZOS)).enhance(1.18)
    framed = ImageOps.expand(fg, border=6, fill=(245, 185, 45))
    bg.paste(framed, ((W - framed.width) // 2, (H - framed.height) // 2))
    framed_path = img_path.replace(".jpg", "_framed.jpg")
    bg.save(framed_path, quality=92)
    clip = ImageClip(framed_path).set_duration(duration_sec)
    return clip.resize(lambda t: 1.0 + 0.08 * (t / max(duration_sec, 0.1))).set_position("center")

voice_audio = AudioFileClip("voice.mp3")
target_duration = min(voice_audio.duration, meta.get("max_clip_sec", 50.0)) if is_short else voice_audio.duration
voice_audio = voice_audio.subclip(0, target_duration)
final_audio = CompositeAudioClip([voice_audio.volumex(1.18), AudioFileClip("bgm_ready.wav")])

clip_files = sorted(glob.glob("clip_*.mp4"), key=lambda x: int(re.search(r'(\d+)', x).group(1)))
photo_files = sorted(glob.glob("person_*.jpg"))
photo_clips = [build_ken_burns_photo_clip(pf, 3.2 if is_short else 4.8) for pf in photo_files]

cut_limit = 2.6 if is_short else 6.5
video_clips = []
for vf in clip_files:
    try:
        rc = VideoFileClip(vf).without_audio()
        rc = rc.subclip(0, min(rc.duration, cut_limit))
        rc = rc.resize(height=H).crop(x_center=rc.w / 2, width=W, height=H) if is_short else rc.resize((W, H))
        video_clips.append(rc)
    except Exception:
        continue

mixed_clips = []
p_idx = 0
for v_idx, vc in enumerate(video_clips):
    if p_idx < len(photo_clips) and v_idx in (1, 4, 8):
        mixed_clips.append(photo_clips[p_idx]); p_idx += 1
    mixed_clips.append(vc)
while p_idx < len(photo_clips):
    mixed_clips.append(photo_clips[p_idx]); p_idx += 1

base_video = concatenate_videoclips(mixed_clips, method="compose").subclip(0, target_duration)

vig = Image.new("RGBA", (W, H), (0, 0, 0, 0))
vd = ImageDraw.Draw(vig)
for step in range(90):
    alpha = int(150 * ((1.0 - step / 90.0) ** 2))
    vd.rectangle((step, step, W - step, H - step), outline=(0, 0, 0, alpha))
draw_mixed_multiline(vd, (W // 2, 42 if is_short else 34), "KHALEEL THE MOTIVATION", size=22, fill=(245, 200, 70, 210), anchor="mm", stroke_width=2)
vig.save("vignette.png")

def fmt_srt(sec):
    h, m, s = int(sec // 3600), int((sec % 3600) // 60), int(sec % 60)
    ms = int((sec - int(sec)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

# Exact boundary-locked subtitle chunker (supports both SentenceBoundary & WordBoundary)
timings = json.load(open("word_timings.json", encoding="utf-8")) if os.path.exists("word_timings.json") else []
timed_chunks = []
chunk_words = 4 if is_short else 5

if timings:
    for item in timings:
        s_t, e_t = item["start"], min(item["end"], target_duration)
        if s_t >= target_duration or (e_t - s_t) < 0.15:
            continue
        words = item.get("text", "").split()
        if not words:
            continue
        sub_phrases = [" ".join(words[i:i+chunk_words]) for i in range(0, len(words), chunk_words)]
        tot_c = max(sum(len(sp) for sp in sub_phrases), 1)
        cur = s_t
        for sp in sub_phrases:
            nxt = min(cur + (e_t - s_t) * (len(sp) / tot_c), target_duration)
            if nxt - cur >= 0.15:
                timed_chunks.append((cur, nxt, sp))
            cur = nxt
else:
    raw_phrases = [p.strip() for p in re.split(r'(?<=[.!?,;])\s+', script_text) if p.strip()]
    phrases = [" ".join(p.split()[i:i+chunk_words]) for p in raw_phrases for i in range(0, len(p.split()), chunk_words)]
    total_chars = max(sum(len(p) for p in phrases), 1)
    cur_s = 0.0
    for phrase in phrases:
        end_s = min(cur_s + target_duration * (len(phrase) / total_chars), target_duration)
        if end_s - cur_s >= 0.25:
            timed_chunks.append((cur_s, end_s, phrase))
        cur_s = end_s

sub_clips = [base_video, ImageClip("vignette.png").set_start(0).set_duration(target_duration)]
if is_short:
    top_banner = Image.new("RGBA", (W, 92), (180, 95, 10, 235))
    bd = ImageDraw.Draw(top_banner)
    draw_mixed_multiline(bd, (W // 2, 46), meta.get("top_badge", "MINDSET SHIFT").upper(), size=36, fill=(255, 255, 255, 255), anchor="mm", stroke_width=2)
    top_banner.save("top_banner.png")
    sub_clips.append(ImageClip("top_banner.png").set_start(0).set_duration(target_duration).set_position(("center", 82)))

y_sub, box_h = (860, 155) if is_short else (550, 145)
with open("captions.srt", "w", encoding="utf-8") as srt_out:
    for idx, (s_t, e_t, phrase) in enumerate(timed_chunks, 1):
        srt_out.write(f"{idx}\n{fmt_srt(s_t)} --> {fmt_srt(e_t)}\n{phrase}\n\n")
        wrapped = "\n".join(textwrap.wrap(phrase, width=22 if is_short else 42)[:2])
        cap_img = Image.new("RGBA", (W, box_h), (0, 0, 0, 205))
        d = ImageDraw.Draw(cap_img)
        draw_mixed_multiline(d, (W // 2, box_h // 2), wrapped, size=44, fill=(255, 235, 55, 255), anchor="mm", stroke_width=3)
        cap_path = f"sub_{idx}.png"
        cap_img.save(cap_path)
        sub_clips.append(ImageClip(cap_path).set_start(s_t).set_duration(e_t - s_t).set_position(("center", y_sub)))

prog_bar = ColorClip(size=(W, 10), color=(245, 185, 45)).set_duration(target_duration)
prog_bar = prog_bar.resize(lambda t: (max(2, int(W * (t / max(target_duration, 0.1)))), 10)).set_position((0, H - 10))
sub_clips.append(prog_bar)

print(f"3. Rendering pro mixed video with {len(timed_chunks)} boundary-synced subtitles...", flush=True)
final_video = CompositeVideoClip(sub_clips).set_audio(final_audio)
final_video.write_videofile("youtube_ready_video.mp4", fps=24, codec="libx264", audio_codec="aac", logger=None)
print("4. Pro video rendered cleanly! Handing off to upload.py...", flush=True)

if not is_short:
    thumb_src = "person_0.jpg" if os.path.exists("person_0.jpg") else "frame_bg.png"
    if thumb_src == "frame_bg.png":
        base_video.save_frame("frame_bg.png", t=min(2.0, target_duration / 2.0))
    thumb_bg = ImageEnhance.Color(ImageEnhance.Contrast(ImageOps.fit(Image.open(thumb_src).convert("RGB"), (1280, 720), method=Image.LANCZOS)).enhance(1.35)).enhance(1.25)
    grad = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(grad)
    for x in range(1280):
        g_draw.line([(x, 0), (x, 720)], fill=(12, 10, 22, int(max(35, 225 - (x / 1280.0) * 190))))
    comp = Image.alpha_composite(thumb_bg.convert("RGBA"), grad).convert("RGB")
    draw = ImageDraw.Draw(comp)
    draw.rectangle((0, 0, 22, 720), fill=(245, 165, 20))
    words = meta.get("thumb_text", "RISE AGAIN").upper().split()
    lines = [" ".join(words[i:i+2]) for i in range(0, len(words), 2)][:3]
    colors = [(255, 255, 255), (255, 220, 50), (255, 130, 50)]
    for idx_l, line in enumerate(lines):
        draw_mixed_multiline(draw, (75, 165 + idx_l * 155), line, size=82, fill=colors[idx_l % 3], anchor="lm", stroke_width=4, stroke_fill=(0, 0, 0))
    comp.save("thumbnail.jpg", quality=95)
