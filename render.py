import os, re, glob, json, textwrap
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageOps
Image.ANTIALIAS = Image.LANCZOS
from moviepy.editor import (
    VideoFileClip, AudioFileClip, ImageClip,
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
    # Frame portrait cleanly onto dark cinematic backdrop with warm contrast enhancement
    raw = Image.open(img_path).convert("RGB")
    bg = ImageOps.fit(raw, (W, H), method=Image.LANCZOS)
    bg = ImageEnhance.Brightness(bg).enhance(0.25)
    fg_box = (int(W * 0.86), int(H * 0.56)) if is_short else (int(W * 0.62), int(H * 0.86))
    fg = ImageOps.contain(raw, fg_box, method=Image.LANCZOS)
    fg = ImageEnhance.Contrast(fg).enhance(1.18)
    framed = ImageOps.expand(fg, border=6, fill=(245, 185, 45))
    bg.paste(framed, ((W - framed.width) // 2, (H - framed.height) // 2))
    framed_path = img_path.replace(".jpg", "_framed.jpg")
    bg.save(framed_path, quality=92)
    clip = ImageClip(framed_path).set_duration(duration_sec)
    # Smooth 8% Ken Burns slow zoom-in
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

# Interleave Ken Burns real-person portraits every 2-3 motion clips!
mixed_clips = []
p_idx = 0
for v_idx, vc in enumerate(video_clips):
    if p_idx < len(photo_clips) and v_idx in (1, 4, 8):
        mixed_clips.append(photo_clips[p_idx])
        p_idx += 1
    mixed_clips.append(vc)
while p_idx < len(photo_clips):
    mixed_clips.append(photo_clips[p_idx])
    p_idx += 1

base_video = concatenate_videoclips(mixed_clips, method="compose").subclip(0, target_duration)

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
    draw_mixed_multiline(bd, (W // 2, 47), meta.get("top_badge", "MINDSET SHIFT").upper(), size=38, fill=(255, 255, 255, 255), anchor="mm", stroke_width=2)
    top_banner.save("top_banner.png")
    sub_clips.append(ImageClip("top_banner.png").set_start(0).set_duration(target_duration).set_position(("center", 80)))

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
        draw_mixed_multiline(d, (W // 2, box_h // 2), wrapped, size=44, fill=(255, 235, 55, 255), anchor="mm", stroke_width=3)
        cap_path = f"sub_{idx}.png"
        cap_img.save(cap_path)
        sub_clips.append(ImageClip(cap_path).set_start(cur_s).set_duration(end_s - cur_s).set_position(("center", y_sub)))
        cur_s = end_s

print(f"3. Rendering mixed video ({len(video_clips)} clips + {len(photo_clips)} Ken Burns portraits) with {len(sub_clips) - 1} overlays...", flush=True)
final_video = CompositeVideoClip(sub_clips).set_audio(final_audio)
final_video.write_videofile("youtube_ready_video.mp4", fps=24, codec="libx264", audio_codec="aac", logger=None)
print("4. Mixed video rendered cleanly! Handing off to upload.py...", flush=True)

if not is_short:
    # Prefer real portrait for thumbnail background when available!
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
