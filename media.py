import os, json, requests
from PIL import Image
from io import BytesIO
import numpy as np
from scipy.io.wavfile import write as write_wav
from moviepy.editor import AudioFileClip

meta = json.load(open("video_meta.json", encoding="utf-8"))
PIXABAY_API_KEY = os.environ["PIXABAY_API_KEY"]
is_short = (meta.get("mode", "short") == "short")

va = AudioFileClip("voice.mp3")
target_duration = min(va.duration, meta.get("max_clip_sec", 50.0)) if is_short else va.duration
# Measure real voice energy envelope at 20Hz to auto-duck music whenever the narrator speaks!
fps_env = 20
voice_sub = va.subclip(0, target_duration)
samples = voice_sub.to_soundarray(fps=4410)
mono = np.mean(np.abs(samples), axis=1) if samples.ndim > 1 else np.abs(samples)
step = max(int(4410 / fps_env), 1)
env_raw = np.array([np.mean(mono[i:i+step]) for i in range(0, len(mono), step)])
env_norm = np.clip(env_raw / (np.percentile(env_raw, 85) or 1.0), 0.0, 1.0)
va.close()

sr = 22050
t = np.linspace(0, target_duration, int(sr * target_duration), endpoint=False)
progress = np.clip(t / max(target_duration, 1.0), 0.0, 1.0)
t_env = np.linspace(0, target_duration, len(env_norm), endpoint=False)
voice_active = np.interp(t, t_env, env_norm)
# Duck music down to 35% when speaking, swell up to 100% during dramatic pauses!
duck_gain = 1.0 - 0.65 * voice_active

chords = [[110.0, 130.81, 164.81], [87.31, 110.0, 130.81], [130.81, 164.81, 196.0], [98.0, 123.47, 146.83]]
piano, strings = np.zeros_like(t), np.zeros_like(t)
sub = 0.42 * progress * np.sin(2 * np.pi * 55.0 * t)
for idx_b, start in enumerate(np.arange(0, target_duration, 2.4)):
    mask = (t >= start) & (t < start + 2.4)
    lt = t[mask] - start
    for n_i, freq in enumerate(chords[idx_b % len(chords)]):
        n_m = lt >= (n_i * 0.35)
        p_env = np.zeros_like(lt)
        p_env[n_m] = np.exp(-(lt[n_m] - n_i * 0.35) * 2.2)
        piano[mask] += p_env * (np.sin(2 * np.pi * freq * lt) + 0.25 * np.sin(4 * np.pi * freq * lt))
        strings[mask] += (0.25 + 0.55 * progress[mask]) * np.sin(2 * np.pi * (freq * 2.0) * lt)

wave = (piano + strings + sub) * duck_gain
write_wav("bgm_ready.wav", sr, np.int16((wave / (np.max(np.abs(wave)) or 1.0)) * 0.26 * 32767))

subject = meta.get("subject_name", "").strip()
photo_count = 0
if subject:
    wiki_api = "https://" + "/".join(["commons.wikimedia.org", "w", "api.php"])
    headers = {"User-Agent": "KhaleelMotivationBot/1.0 (https://youtube.com)"}
    try:
        w_res = requests.get(wiki_api, headers=headers, params={
            "action": "query", "generator": "search",
            "gsrsearch": f"filetype:bitmap {subject}", "gsrnamespace": 6,
            "gsrlimit": 6, "prop": "imageinfo", "iiprop": "url|size", "format": "json"
        }, timeout=15).json()
        for p in w_res.get("query", {}).get("pages", {}).values():
            if photo_count >= 3:
                break
            ii = p.get("imageinfo", [{}])[0]
            img_url = ii.get("url", "")
            if ii.get("width", 0) >= 400 and any(img_url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png")):
                img_bytes = requests.get(img_url, headers=headers, timeout=15).content
                Image.open(BytesIO(img_bytes)).convert("RGB").save(f"person_{photo_count}.jpg", quality=92)
                photo_count += 1
        print(f"2A. Downloaded {photo_count} verified portraits for '{subject}'!", flush=True)
    except Exception as e:
        print("2A. Portrait search note:", e, flush=True)

total_vid_time, clip_count = 0.0, 0
vid_api = "/".join(["https:/", "pixabay.com", "api", "videos"]) + "/"
keywords = meta.get("video_keywords", []) + ["sunrise mountain", "lone runner", "city night", "ocean waves"]
cut_limit = 2.6 if is_short else 6.5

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
            with open(f"clip_{clip_count}.mp4", "wb") as f:
                f.write(requests.get(v_url, timeout=20).content)
            total_vid_time += min(float(v.get("duration", 3.0)), cut_limit)
            clip_count += 1
    except Exception:
        continue
print(f"2B. Downloaded {clip_count} emotional motion clips with auto-ducked score!", flush=True)
