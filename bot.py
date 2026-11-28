import os, glob, json, urllib.parse, asyncio, requests, edge_tts
import numpy as np
from scipy.io.wavfile import write as write_wav
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter
Image.ANTIALIAS = Image.LANCZOS

from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import (
    VideoFileClip, AudioFileClip, ImageClip,
    CompositeVideoClip, CompositeAudioClip, concatenate_videoclips
)

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PIXABAY_API_KEY = os.environ["PIXABAY_API_KEY"]
MODE = os.environ.get("VIDEO_MODE", "long")
VOICE = "te-IN-MohanNeural"

telugu_fonts = glob.glob("/usr/share/fonts/**/NotoSansTelugu*.ttf", recursive=True)
FONT_PATH = next(iter(telugu_fonts)) if telugu_fonts else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
print("Using font:", FONT_PATH)

past_topics = open("history.txt", encoding="utf-8").read() if os.path.exists("history.txt") else ""

is_short = (MODE == "short")
word_target = "130 words (strictly under 55 seconds)" if is_short else "750 words (around 5 minutes)"
extra_tag = " #Shorts" if is_short else ""
W, H = (720, 1280) if is_short else (1280, 720)

client = genai.Client(api_key=GEMINI_API_KEY)
prompt = f"""You write #1 viral, goosebumps-inducing Telugu motivational speeches in pure, natural spoken Telugu script (తెలుగు లిపి) for @KHALEELTHEMOTIVATION.
Invent ONE brand-new, high-retention life-changing motivational topic (never repeat: {past_topics[-1200:]}).
Return ONLY valid JSON with these exact keys:
- "title": high-CTR Telugu + English title under 55 characters
- "thumb_text": powerful 3 to 5 word Telugu thumbnail hook in Telugu script (e.g. "ఒంటరిగా పోరాడు గెలుపు నీదే")
- "thumb_prompt": dramatic, cinematic 8k digital art prompt for thumbnail background (e.g. "lone silhouette warrior standing on dark cliff facing giant golden glowing sun through storm clouds, dramatic rim lighting, epic mood, no text")
- "mood": choose ONE word from ["epic", "emotional", "calm"] matching the speech emotion
- "description": emotional Telugu YouTube description with motivational hashtags
- "tags": list of 10 Telugu & English motivational tags
- "keywords": list of 6 simple English stock video search queries (e.g. "lion", "running sunrise", "mountain climb", "hard work gym", "success businessman", "storm ocean")
- "script": powerful spoken Telugu motivational script of {word_target}. Use ONLY natural Telugu words with punctuation (full stops, commas) for dramatic pauses. NO English words, NO headings, NO brackets, NO emojis."""

pkg = None
for m in client.models.list():
    if "gemini" in m.name and "flash" in m.name and "image" not in m.name and "audio" not in m.name:
        try:
            raw = client.models.generate_content(model=m.name, contents=prompt).text
            clean_json = raw.strip().removeprefix("```json").removesuffix("```").strip()
            pkg = json.loads(clean_json)
            break
        except Exception:
            continue

if not pkg:
    raise RuntimeError("Gemini busy; will retry next scheduled run.")

with open("history.txt", "a", encoding="utf-8") as h:
    h.write(pkg.get("title", "") + "\n")

async def make_audio_and_subs():
    communicate = edge_tts.Communicate(pkg.get("script"), VOICE, rate="-5%")
    submaker = edge_tts.SubMaker()
    with open("voice.mp3", "wb") as f:
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                f.write(chunk.get("data"))
            elif chunk.get("type") == "WordBoundary":
                submaker.feed(chunk)
    with open("captions.srt", "w", encoding="utf-8") as srt:
        srt.write(submaker.get_srt())

asyncio.run(make_audio_and_subs())
voice_audio = AudioFileClip("voice.mp3")
target_duration = min(voice_audio.duration, 58.0) if is_short else voice_audio.duration
voice_audio = voice_audio.subclip(0, target_duration)

def generate_mood_music(mood, duration_sec, filename="auto_bgm.wav"):
    sr = 22050
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    chords_map = {
        "epic": [[110.0, 164.81, 220.0, 261.63], [87.31, 130.81, 174.61, 220.0], [130.81, 196.0, 261.63, 329.63], [98.0, 146.83, 196.0, 246.94]],
        "emotional": [[130.81, 164.81, 196.0, 246.94], [110.0, 130.81, 164.81, 196.0], [87.31, 110.0, 130.81, 174.61], [98.0, 123.47, 146.83, 196.0]],
        "calm": [[174.61, 220.0, 261.63, 329.63], [130.81, 164.81, 196.0, 246.94], [146.83, 174.61, 220.0, 261.63], [196.0, 246.94, 293.66, 349.23]]
    }
    prog = chords_map.get(mood, chords_map["epic"])
    bar_len = 4.0
    wave = np.zeros_like(t)
    for i, start in enumerate(np.arange(0, duration_sec, bar_len)):
        mask = (t >= start) & (t < start + bar_len)
        local_t = t[mask] - start
        env = np.sin(np.pi * np.minimum(local_t / bar_len, 1.0)) ** 0.6
        chord = prog[i % len(prog)]
        bar_sig = sum(np.sin(2 * np.pi * f * local_t) for f in chord) / len(chord)
        wave[mask] = bar_sig * env
    audio_int16 = np.int16(wave * 0.11 * 32767)
    write_wav(filename, sr, audio_int16)

generate_mood_music(pkg.get("mood", "epic"), target_duration)
bgm_audio = AudioFileClip("auto_bgm.wav")
final_audio = CompositeAudioClip([voice_audio, bgm_audio])

clips, total_vid_time, clip_count = [], 0, 0
base_endpoint = "/".join(["https:/", "pixabay.com", "api", "videos"]) + "/"
for kw in pkg.get("keywords", ["lion", "sunrise mountain", "running athlete", "storm"]):
    if total_vid_time >= target_duration:
        break
    res = requests.get(base_endpoint, params={"key": PIXABAY_API_KEY, "q": kw, "video_type": "film", "per_page": 4}).json()
    for v in res.get("hits", []):
        if total_vid_time >= target_duration:
            break
        vids = v.get("videos", {})
        vid_url = vids.get("medium", {}).get("url") or vids.get("small", {}).get("url")
        if not vid_url:
            continue
        fname = f"clip_{clip_count}.mp4"
        with open(fname, "wb") as f:
            f.write(requests.get(vid_url).content)
        raw_clip = VideoFileClip(fname).without_audio()
        if is_short:
            clip = raw_clip.resize(height=H)
            clip = clip.crop(x_center=clip.w/2, width=W, height=H)
        else:
            clip = raw_clip.resize((W, H))
        clips.append(clip)
        total_vid_time += clip.duration
        clip_count += 1

base_video = concatenate_videoclips(clips, method="compose").subclip(0, target_duration)

def srt_time_to_sec(t):
    h, m, s_ms = t.split(":")
    s, ms = s_ms.split(",")
    return int(h)*3600 + int(m)*60 + int(s) + int(ms)/1000.0

with open("captions.srt", "r", encoding="utf-8") as f:
    blocks = f.read().strip().split("\n\n")

sub_clips = [base_video]
font_sub = ImageFont.truetype(FONT_PATH, 40 if is_short else 44)
y_pos = int(H * 0.72) if is_short else 570

for idx, b in enumerate(blocks):
    lines = b.split("\n")
    if len(lines) >= 3:
        it = iter(lines)
        next(it)
        timestamp_line = next(it)
        text = " ".join(it).strip()
        if "-->" in timestamp_line and text:
            start_str, end_str = timestamp_line.split("-->")
            start_s = srt_time_to_sec(start_str.strip())
            end_s = min(srt_time_to_sec(end_str.strip()), target_duration)
            if end_s <= start_s:
                continue
            cap_img = Image.new("RGBA", (W, 130), (0, 0, 0, 195))
            d = ImageDraw.Draw(cap_img)
            d.text(
                (W // 2, 65),
                text[:42],
                fill=(255, 225, 45, 255),
                font=font_sub,
                anchor="mm",
                stroke_width=2,
                stroke_fill=(0, 0, 0, 255)
            )
            cap_path = f"sub_{idx}.png"
            cap_img.save(cap_path)
            sub_clips.append(
                ImageClip(cap_path)
                .set_start(start_s)
                .set_duration(end_s - start_s)
                .set_position(("center", y_pos))
            )

print(f"Added {len(sub_clips) - 1} burned-in Telugu subtitle overlays!")
final_video = CompositeVideoClip(sub_clips).set_audio(final_audio)
final_video.write_videofile("youtube_ready_video.mp4", fps=24, codec="libx264", audio_codec="aac")

# Studio-Grade AI Thumbnail Generator (Flat, Zero-Nesting Structure)
thumb_bg = Image.new("RGB", (1280, 720), color=(20, 12, 12))
t_prompt = pkg.get("thumb_prompt", "lone warrior silhouette standing on dark cliff facing golden sunrise storm clouds, dramatic rim lighting")
encoded_p = urllib.parse.quote(f"{t_prompt}, cinematic 8k ultra detailed dramatic lighting, no text, no watermark")
base_ai = "/".join(["https:/", "image.pollinations.ai", "prompt", encoded_p])
ai_url = f"{base_ai}?width=1280&height=720&nologo=true&seed=77"

try:
    r = requests.get(ai_url, timeout=45)
    if r.status_code == 200 and len(r.content) > 10000:
        with open("ai_thumb.jpg", "wb") as f:
            f.write(r.content)
        thumb_bg = Image.open("ai_thumb.jpg").convert("RGB").resize((1280, 720))
        print("Generated custom AI thumbnail artwork!")
except Exception as e:
    print("Using dark studio background for thumbnail:", e)

thumb_bg = ImageEnhance.Contrast(thumb_bg).enhance(1.25)
thumb_bg = ImageEnhance.Color(thumb_bg).enhance(1.2)

grad = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
g_draw = ImageDraw.Draw(grad)
for x in range(1280):
    alpha = int(max(45, 225 - (x / 1280.0) * 180))
    g_draw.line([(x, 0), (x, 720)], fill=(8, 6, 10, alpha))

glow = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
glow_d = ImageDraw.Draw(glow)
glow_d.ellipse((40, 120, 760, 620), fill=(255, 170, 0, 55))
glow = glow.filter(ImageFilter.GaussianBlur(70))

comp = Image.alpha_composite(thumb_bg.convert("RGBA"), grad)
comp = Image.alpha_composite(comp, glow).convert("RGB")
draw = ImageDraw.Draw(comp)

