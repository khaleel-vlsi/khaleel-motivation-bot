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

telugu_fonts = glob.glob("/usr/share/fonts/**/NotoSansTelugu*.ttf", recursive=True)
FONT_PATH = next(iter(telugu_fonts)) if telugu_fonts else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

voice_audio = AudioFileClip("voice.mp3")
target_duration = min(voice_audio.duration, 56.0) if is_short else voice_audio.duration
voice_audio = voice_audio.subclip(0, target_duration)
final_audio = CompositeAudioClip([voice_audio.volumex(1.15), AudioFileClip("bgm_ready.wav")])

clip_files = sorted(glob.glob("clip_*.mp4"), key=lambda x: int(re.search(r'(\d+)', x).group(1)))
cut_limit = 4.5 if is_short else 8.0
clips = []
for vf in clip_files:
    rc = VideoFileClip(vf).without_audio()
    rc = rc.subclip(0, min(rc.duration, cut_limit))
    rc = rc.resize(height=H).crop(x_center=rc.w / 2, width=W, height=H) if is_short else rc.resize((W, H))
    clips.append(rc)

base_video = concatenate_videoclips(clips, method="compose").subclip(0, target_duration)

def fmt_srt(sec):
    h, m, s = int(sec // 3600), int((sec % 3600) // 60), int(sec % 60)
    ms = int((sec - int(sec)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

raw_phrases = [p.strip() for p in re.split(r'(?<=[.!?।,])\s+', script_text) if p.strip()]
phrases = [" ".join(p.split()[i:i+5]) for p in raw_phrases for i in range(0, len(p.split()), 5)]
total_chars = max(sum(len(p) for p in phrases), 1)

sub_clips = [base_video]
font_sub = ImageFont.truetype(FONT_PATH, 38 if is_short else 42)
y_sub, box_h, cur_s = (900, 160, 0.0) if is_short else (555, 140, 0.0)

with open("captions.srt", "w", encoding="utf-8") as srt_out:
    for idx, phrase in enumerate(phrases, 1):
        dur = target_duration * (len(phrase) / total_chars)
        end_s = min(cur_s + dur, target_duration)
        if end_s - cur_s < 0.25:
            continue
        srt_out.write(f"{idx}\n{fmt_srt(cur_s)} --> {fmt_srt(end_s)}\n{phrase}\n\n")
        wrapped = "\n".join(textwrap.wrap(phrase, width=22 if is_short else 38)[:2])
        cap_img = Image.new("RGBA", (W, box_h), (0, 0, 0, 215))
        d = ImageDraw.Draw(cap_img)
        d.multiline_text((W // 2, box_h // 2), wrapped, fill=(255, 230, 50, 255), font=font_sub, anchor="mm", align="center", stroke_width=2, stroke_fill=(0, 0, 0, 255))
        cap_path = f"sub_{idx}.png"
        cap_img.save(cap_path)
        sub_clips.append(ImageClip(cap_path).set_start(cur_s).set_duration(end_s - cur_s).set_position(("center", y_sub)))
        cur_s = end_s

print(f"3. Rendering video with {len(sub_clips) - 1} yellow Telugu subtitle overlays...", flush=True)
final_video = CompositeVideoClip(sub_clips).set_audio(final_audio)
final_video.write_videofile("youtube_ready_video.mp4", fps=24, codec="libx264", audio_codec="aac", logger=None)
print("4. Video rendered cleanly! Handing off to upload.py...", flush=True)

if not is_short:
    base_video.save_frame("frame_bg.jpg", t=min(2.0, target_duration / 2.0))
    thumb_bg = ImageEnhance.Color(ImageEnhance.Contrast(Image.open("frame_bg.jpg").convert("RGB").resize((1280, 720))).enhance(1.3)).enhance(1.25)
    grad = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(grad)
    for x in range(1280):
        g_draw.line([(x, 0), (x, 720)], fill=(10, 6, 8, int(max(35, 225 - (x / 1280.0) * 190))))
    comp = Image.alpha_composite(thumb_bg.convert("RGBA"), grad).convert("RGB")
    draw = ImageDraw.Draw(comp)
    draw.rectangle((0, 0, 22, 720), fill=(220, 38, 38))
    font_thumb = ImageFont.truetype(FONT_PATH, 88)
    words = meta.get("thumb_text", "నీ జీవితం మారుతుంది").strip().split()
    lines = [" ".join(words[i:i+2]) for i in range(0, len(words), 2)][:3]
    colors = [(255, 255, 255), (255, 220, 45), (255, 90, 90)]
    for idx_l, line in enumerate(lines):
        draw.text((75, 165 + idx_l * 155), line, fill=colors[idx_l % 3], font=font_thumb, anchor="lm", stroke_width=4, stroke_fill=(0, 0, 0))
    comp.save("thumbnail.jpg", quality=95)
