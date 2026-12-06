import os, time, json, asyncio, requests, edge_tts
from gtts import gTTS
import numpy as np
from scipy.io.wavfile import write as write_wav
from google import genai
from moviepy.editor import AudioFileClip

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PIXABAY_API_KEY = os.environ["PIXABAY_API_KEY"]
MODE = os.environ.get("VIDEO_MODE", "short")

past_lines = [l.strip() for l in open("history.txt", encoding="utf-8").readlines() if l.strip()] if os.path.exists("history.txt") else []
past_topics = "\n".join(past_lines[-35:])

if MODE == "short":
    short_buckets = [
        ("short_25_30s", "68 words (strictly 25 to 30 seconds — ultra-fast punchy hook + single turning point)", 32.0),
        ("short_35_40s", "92 words (strictly 35 to 40 seconds — crisp story arc + sharp insight)", 42.0),
        ("short_43_48s", "115 words (strictly 43 to 48 seconds — full 7-beat emotional micro-story)", 50.0),
        ("short_50_58s", "138 words (strictly 50 to 58 seconds — deep biographical twist + loop ending)", 59.0)
    ]
    experiment_bucket, word_target, max_clip_sec = short_buckets[len(past_lines) % len(short_buckets)]
    extra_tag = " #Shorts"
elif MODE == "documentary":
    experiment_bucket = "sunday_documentary_8_10m"
    word_target = "1380 words (strictly 8.5 to 10 minutes — deep, multi-chapter verified biography & psychological documentary with zero filler)"
    max_clip_sec = 620.0
    extra_tag = ""
else:
    experiment_bucket = "daily_long_5_6m"
    word_target = "880 words (around 5.5 to 6.5 minutes)"
    max_clip_sec = 420.0
    extra_tag = ""

pillars = [
    ("Real-Life Comeback Biographies", "VERIFIED REAL-LIFE COMEBACK BIOGRAPHY (e.g., Arunima Sinha, Dr. APJ Abdul Kalam, Ratan Tata, Abraham Lincoln, or J.K. Rowling — strictly verified historical facts only, zero invented details)"),
    ("Psychology of Mental Toughness", "PSYCHOLOGY OF MENTAL TOUGHNESS & SILENT DISCIPLINE (how elite performers rewire pain, rejection, and loneliness into unstoppable daily consistency)"),
    ("Middle-Class Struggle to Mastery", "MIDDLE-CLASS STRUGGLE TO SELF-MADE MASTERY (relatable Indian & global real-world turning point where failure became the exact blueprint for success)"),
    ("Dark-to-Light Resilience", "DARK-TO-LIGHT RESILIENCE STORY (overcoming financial loss, self-doubt, or public humiliation through one radical mindset shift)")
]
pillar_name, chosen_pillar = pillars[len(past_lines) % len(pillars)]

client = genai.Client(api_key=GEMINI_API_KEY)
prompt = f"""You are the lead Telugu motivational storyteller and psychology researcher for the YouTube channel 'Khaleel The Motivation' (~6,970 subscribers).
MANDATORY CONTENT PILLAR: {chosen_pillar}
Never repeat any topic or person from: {past_topics}

CRITICAL STORYTELLING & ACCURACY RULES:
- NEVER invent fake events, fake quotes, or fake statistics about real people. Use only verified, historically true facts.
- ZERO generic AI clichés (ban phrases like "Success is not final", "Believe in yourself", "In today's video").
- Build a 7-BEAT EMOTIONAL PROGRESSION in natural, powerful spoken Telugu:
  1. 0–3 SECONDS HOOK: Open with an emotionally raw moment, turning point, or piercing question.
  2. RELATABLE PROBLEM: Mirror the exact silent pain the viewer feels at 2 AM.
  3. REAL STORY: Tell the verified real-life turning point with vivid sensory detail.
  4. UNEXPECTED PSYCHOLOGICAL INSIGHT: Reveal the counter-intuitive truth behind why they succeeded when others quit.
  5. PRACTICAL LESSON: Give concrete actions the viewer can apply tonight.
  6. EMOTIONAL CLIMAX: Build intensity toward a powerful realization.
  7. UNFORGETTABLE ENDING: Close with a resonant final line.
- Length: {word_target}. Short 6-to-9 word sentences. NO headings, NO brackets, NO emojis in "script".

Return ONLY valid JSON with these exact keys:
- "title_options": list of 3 high-CTR curiosity & emotion-driven titles (under 55 chars each, do NOT include #Shorts)
- "thumbnail_concepts": list of 3 distinct high-contrast thumbnail visual + 3-word text ideas
- "top_badge": 2 to 3 ALL-CAPS English/Telugu hook words for Short top banner
- "thumb_text": punchy 3-word English/Telugu thumbnail text in ALL CAPS
- "description": emotional Telugu + English YouTube description with storytelling takeaways & hashtags
- "tags": list of 12 Telugu & English motivational storytelling SEO tags
- "video_keywords": list of 14 cinematic, emotional 2-word Pixabay video search queries
- "script": spoken Telugu script following all 7 beats above."""

pkg = None
for m in client.models.list():
    if "gemini" in m.name and "flash" in m.name and "image" not in m.name and "audio" not in m.name:
        try:
            raw = client.models.generate_content(model=m.name, contents=prompt).text
            pkg = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
            break
        except Exception:
            continue

if not pkg:
    raise RuntimeError("Gemini busy; will retry next scheduled run.")

titles = pkg.get("title_options", ["Khaleel The Motivation"])
chosen_title = (titles[0] + extra_tag)[:95]
meta_out = dict(
    title=chosen_title,
    title_options=titles,
    thumbnail_concepts=pkg.get("thumbnail_concepts", []),
    pillar=pillar_name,
    experiment_bucket=experiment_bucket,
    max_clip_sec=max_clip_sec,
    top_badge=pkg.get("top_badge", "MINDSET SHIFT"),
    description=pkg.get("description", ""),
    tags=pkg.get("tags", []),
    mode=MODE,
    script=pkg.get("script", ""),
    thumb_text=pkg.get("thumb_text", "RISE AGAIN")
)
json.dump(meta_out, open("video_meta.json", "w", encoding="utf-8"), ensure_ascii=False)

async def try_edge_tts(script_text, voice_name):
    communicate = edge_tts.Communicate(script_text, voice_name, rate="+2%")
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
                print(f"1. Generated Telugu storytelling voiceover ({experiment_bucket}) with {v_name}", flush=True)
                audio_ok = True
                break
        except Exception:
            time.sleep(3)
    if audio_ok:
        break

if not audio_ok:
    gTTS(text=script_text, lang="te").save("voice.mp3")

va = AudioFileClip("voice.mp3")
target_duration = min(va.duration, max_clip_sec)
va.close()

def generate_emotional_score(duration_sec, filename="bgm_ready.wav"):
    sr = 22050
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    progress = np.clip(t / max(duration_sec, 1.0), 0.0, 1.0)
    chords = [
        [110.0, 130.81, 164.81],
        [87.31, 110.0, 130.81],
        [130.81, 164.81, 196.0],
        [98.0, 123.47, 146.83]
    ]
    bar_len = 2.4
    piano = np.zeros_like(t)
    strings = np.zeros_like(t)
    sub = 0.40 * progress * np.sin(2 * np.pi * 55.0 * t)
    for idx_b, start in enumerate(np.arange(0, duration_sec, bar_len)):
        mask = (t >= start) & (t < start + bar_len)
        lt = t[mask] - start
        c = chords[idx_b % len(chords)]
        for n_i, freq in enumerate(c):
            delay = n_i * 0.35
            n_m = lt >= delay
            p_env = np.zeros_like(lt)
            p_env[n_m] = np.exp(-(lt[n_m] - delay) * 2.2)
            piano[mask] += p_env * (np.sin(2 * np.pi * freq * lt) + 0.25 * np.sin(4 * np.pi * freq * lt))
            strings[mask] += (0.25 + 0.55 * progress[mask]) * np.sin(2 * np.pi * (freq * 2.0) * lt)
    wave = piano + strings + sub
    peak = np.max(np.abs(wave)) or 1.0
    write_wav(filename, sr, np.int16((wave / peak) * 0.24 * 32767))

generate_emotional_score(target_duration)

total_vid_time, clip_count = 0.0, 0
vid_api = "/".join(["https:/", "pixabay.com", "api", "videos"]) + "/"
keywords = pkg.get("video_keywords", []) + ["sunrise mountain", "lone runner", "city night", "ocean waves", "storm clouds"]
cut_limit = 2.6 if MODE == "short" else 6.5

for kw in keywords:
    if total_vid_time >= target_duration + 8.0:
        break
    try:
        res = requests.get(vid_api, params=dict(key=PIXABAY_API_KEY, q=kw, per_page=6), timeout=15).json()
        for v in res.get("hits", []):
            if total_vid_time >= target_duration + 8.0:
                break
            vids = v.get("videos", {})
            v_url = vids.get("medium", {}).get("url") or vids.get("small", {}).get("url")
            if not v_url:
                continue
            v_file = f"clip_{clip_count}.mp4"
            with open(v_file, "wb") as f:
                f.write(requests.get(v_url, timeout=20).content)
            total_vid_time += min(float(v.get("duration", 3.0)), cut_limit)
            clip_count += 1
    except Exception:
        continue
print(f"2. Downloaded {clip_count} emotional storytelling clips!", flush=True)
