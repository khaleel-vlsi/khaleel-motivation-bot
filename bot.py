import os, re, glob, time, json, random, textwrap, asyncio, requests, edge_tts
from gtts import gTTS
import numpy as np
from scipy.io.wavfile import write as write_wav
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
Image.ANTIALIAS = Image.LANCZOS

from google import genai
from moviepy.editor import (
    VideoFileClip, AudioFileClip, ImageClip,
    CompositeVideoClip, CompositeAudioClip, concatenate_videoclips, afx
)

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PIXABAY_API_KEY = os.environ["PIXABAY_API_KEY"]
MODE = os.environ.get("VIDEO_MODE", "short")

is_short = (MODE == "short")
W, H = (720, 1280) if is_short else (1280, 720)
word_target = "125 words (strictly 45 to 52 seconds)" if is_short else "750 words (around 5 minutes)"
extra_tag = " #Shorts" if is_short else ""

telugu_fonts = glob.glob("/usr/share/fonts/**/NotoSansTelugu*.ttf", recursive=True)
FONT_PATH = next(iter(telugu_fonts)) if telugu_fonts else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
print("Using Telugu font:", FONT_PATH, flush=True)

past_topics = open("history.txt", encoding="utf-8").read() if os.path.exists("history.txt") else ""

client = genai.Client(api_key=GEMINI_API_KEY)
prompt = f"""You write #1 viral, goosebumps-inducing Telugu motivational speeches in natural spoken Telugu script (తెలుగు లిపి) for @KHALEELTHEMOTIVATION.
Invent ONE brand-new, high-retention life-changing motivational topic (never repeat: {past_topics[-1500:]}).
Return ONLY valid JSON with these exact keys:
- "title": high-CTR Telugu + English title under 54 characters (do NOT include #Shorts)
- "thumb_text": powerful 3 to 4 word Telugu thumbnail hook in Telugu script (e.g. "ఒంటరిగా పోరాడు గెలుపు నీదే")
- "mood": choose ONE word from ["epic", "emotional", "calm"]
- "description": emotional Telugu YouTube description with motivational hashtags
- "tags": list of 10 Telugu & English motivational tags
- "keywords": list of 8 simple English stock video search queries (e.g. "lion dark", "running sunrise", "mountain climb", "hard work gym", "success businessman", "storm ocean", "eagle flying", "lone warrior")
- "script": powerful spoken Telugu motivational script of {word_target}. Start with a goosebumps-inducing 3-second hook! Use ONLY natural conversational Telugu words with punctuation (full stops, commas, exclamation marks) for dramatic pauses. NO English words, NO headings, NO brackets, NO emojis."""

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

final_title = (pkg.get("title", "Telugu Motivation") + extra_tag)[:95]
meta_out = dict(title=final_title, description=pkg.get("description", ""), tags=pkg.get("tags", []), mode=MODE)
json.dump(meta_out, open("video_meta.json", "w", encoding="utf-8"))

async def try_edge_tts(script_text, voice_name):
    communicate = edge_tts.Communicate(script_text, voice_name, rate="-4%")
    with open("voice.mp3", "wb") as f:
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                f.write(chunk.get("data"))

script_text = pkg.get("script", "")
audio_ok = False
for v_name in ["te-IN-MohanNeural", "te-IN-ShrutiNeural"]:
    for attempt in range(2):
        try:
            asyncio.run(try_edge_tts(script_text, v_name))
            if os.path.exists("voice.mp3") and os.path.getsize("voice.mp3") > 10000:
                print(f"1. Generated Telugu voiceover with {v_name}", flush=True)
                audio_ok = True
                break
        except Exception as e:
            print(f"{v_name} attempt {attempt + 1} note:", e, flush=True)
            time.sleep(3)
    if audio_ok:
        break

if not audio_ok:
    print("1. Using gTTS Telugu backup voice engine...", flush=True)
    gTTS(text=script_text, lang="te").save("voice.mp3")

voice_audio = AudioFileClip("voice.mp3")
target_duration = min(voice_audio.duration, 56.0) if is_short else voice_audio.duration
voice_audio = voice_audio.subclip(0, target_duration)

# Rich Cinematic Piano + Sub-Bass + String Pad Generator (24% Audible Mix)
def generate_cinematic_bgm(mood, duration_sec, filename="auto_bgm.wav"):
    sr = 22050
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    chords_map = {
        "epic": [[110.0, 164.81, 220.0, 261.63, 329.63], [87.31, 130.81, 174.61, 220.0, 261.63], [130.81, 196.0, 261.63, 329.63, 392.0], [98.0, 146.83, 196.0, 246.94, 293.66]],
        "emotional": [[130.81, 164.81, 196.0, 246.94, 329.63], [110.0, 130.81, 164.81, 196.0, 261.63], [87.31, 110.0, 130.81, 174.61, 220.0], [98.0, 123.47, 146.83, 196.0, 246.94]],
        "calm": [[174.61, 220.0, 261.63, 329.63, 392.0], [130.81, 164.81, 196.0, 246.94, 293.66], [146.83, 174.61, 220.0, 261.63, 329.63], [196.0, 246.94, 293.66, 349.23, 440.0]]
    }
    prog = chords_map.get(mood, chords_map["epic"])
    bar_len = 4.0
    wave = np.zeros_like(t)
    for i, start in enumerate(np.arange(0, duration_sec, bar_len)):
        mask = (t >= start) & (t < start + bar_len)
        local_t = t[mask] - start
        chord = prog[i % len(prog)]
        # Warm string pad + deep sub-bass octave
        pad_env = np.sin(np.pi * np.minimum(local_t / bar_len, 1.0)) ** 0.55
        pad = sum(np.sin(2 * np.pi * f * local_t) + 0.35 * np.sin(2 * np.pi * (f * 2) * local_t) for f in chord) / len(chord)
        sub_bass = 0.85 * np.sin(2 * np.pi * (chord * 0.5) * local_t) * np.exp(-local_t * 0.8)
        # Emotional piano arpeggio notes every 0.5s
        arp = np.zeros_like(local_t)
        for step_idx in range(8):
            note_start = step_idx * 0.5
            n_mask = (local_t >= note_start) & (local_t < note_start + 0.8)
            nt = local_t[n_mask] - note_start
            note_freq = chord[(step_idx + 1) % len(chord)] * 2.0
            arp[n_mask] += 0.65 * np.exp(-nt * 3.8) * (np.sin(2 * np.pi * note_freq * nt) + 0.3 * np.sin(4 * np.pi * note_freq * nt))
        wave[mask] = (pad * pad_env) + sub_bass + arp
    peak = np.max(np.abs(wave)) or 1.0
    wave = (wave / peak) * 0.24
    write_wav(filename, sr, np.int16(wave * 32767))

# Use custom MP3s from music/ folder if uploaded, otherwise use rich 24% cinematic piano+bass synthesizer
custom_tracks = glob.glob("music/*.mp3") + glob.glob("music/*.wav")
if custom_tracks:
    chosen_bgm = random.choice(custom_tracks)
    print("Using custom motivational BGM track:", chosen_bgm, flush=True)
    bgm_clip = afx.audio_loop(AudioFileClip(chosen_bgm), duration=target_duration).volumex(0.24)
else:
    generate_cinematic_bgm(pkg.get("mood", "epic"), target_duration)
    bgm_clip = AudioFileClip("auto_bgm.wav")

final_audio = CompositeAudioClip([voice_audio.volumex(1.15), bgm_clip])

clips, total_vid_time, clip_count = [], 0.0, 0
vid_api = "/".join(["https:/", "pixabay.com", "api", "videos"]) + "/"
keywords = pkg.get("keywords", []) + ["lion dark", "sunrise mountain", "running athlete", "storm ocean", "eagle flying"]
cut_limit = 4.5 if is_short else 8.0

for kw in keywords:
    if total_vid_time >= target_duration:
        break
    try:
        res = requests.get(vid_api, params=dict(key=PIXABAY_API_KEY, q=kw, per_page=4), timeout=15).json()
        for v in res.get("hits", []):
            if total_vid_time >= target_duration:
                break
            vids = v.get("videos", {})
            v_url = vids.get("medium", {}).get("url") or vids.get("small", {}).get("url")
            if not v_url:
                continue
            v_file = f"clip_{clip_count}.mp4"
            with open(v_file, "wb") as f:
                f.write(requests.get(v_url, timeout=20).content)
            rc = VideoFileClip(v_file).without_audio()
            rc = rc.subclip(0, min(rc.duration, cut_limit))
            if is_short:
                rc = rc.resize(height=H).crop(x_center=rc.w / 2, width=W, height=H)
            else:
                rc = rc.resize((W, H))
            clips.append(rc)
            total_vid_time += rc.duration
            clip_count += 1
    except Exception:
        continue

print(f"2. Loaded {clip_count} HD motion clips ({total_vid_time:.1f}s total)", flush=True)
base_video = concatenate_videoclips(clips, method="compose").subclip(0, target_duration)

def fmt_srt(sec):
    h, m, s = int(sec // 3600), int((sec % 3600) // 60), int(sec % 60)
    ms = int((sec - int(sec)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

raw_phrases = [p.strip() for p in re.split(r'(?<=[.!?।,])\s+', script_text) if p.strip()]
phrases = []
for p in raw_phrases:
    words_p = p.split()
    for i in range(0, len(words_p), 5):
        phrases.append(" ".join(words_p[i:i+5]))

total_chars = max(sum(len(p) for p in phrases), 1)
sub_clips = [base_video]
font_sub = ImageFont.truetype(FONT_PATH, 38 if is_short else 42)
y_sub = 900 if is_short else 555
box_h = 160 if is_short else 140

cur_s = 0.0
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
        d.multiline_text(
            (W // 2, box_h // 2),
            wrapped,
            fill=(255, 230, 50, 255),
            font=font_sub,
            anchor="mm",
