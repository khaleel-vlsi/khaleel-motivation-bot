import os, time, json, random, sqlite3, asyncio, requests, edge_tts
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

# 1. READ REAL YOUTUBE ANALYTICS INSIGHTS FROM analytics_history.db
winning_hooks_context = ""
avoid_hooks_context = ""
best_short_bucket = None

if os.path.exists("analytics_history.db"):
    try:
        conn = sqlite3.connect("analytics_history.db")
        c = conn.cursor()
        top_rows = c.execute("""
            SELECT v.title, v.hook_line, s.avg_view_percentage, s.subs_gained, v.format
            FROM videos v JOIN snapshots s ON v.video_id = s.video_id
            WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id)
              AND v.format = ? AND s.views >= 50
            ORDER BY (s.avg_view_percentage * 0.6 + s.subs_gained * 4.0) DESC LIMIT 5
        """, (MODE if MODE != "documentary" else "long",)).fetchall()
        if top_rows:
            winning_hooks_context = "\n".join(
                f"- Title: {r[0]} | Hook: '{r[1]}' | Retention: {r[2]}% | Subs Gained: +{r[3]}"
                for r in top_rows
            )

        weak_rows = c.execute("""
            SELECT v.title, v.hook_line, s.avg_view_percentage
            FROM videos v JOIN snapshots s ON v.video_id = s.video_id
            WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id)
              AND v.format = ? AND s.views >= 50
            ORDER BY s.avg_view_percentage ASC LIMIT 3
        """, (MODE if MODE != "documentary" else "long",)).fetchall()
        if weak_rows:
            avoid_hooks_context = "\n".join(
                f"- Low-Retention Title: {r[0]} (Retention: {r[2]}%)" for r in weak_rows
            )

        if MODE == "short":
            b_row = c.execute("""
                SELECT v.experiment_bucket, AVG(s.avg_view_percentage) as avg_ret
                FROM videos v JOIN snapshots s ON v.video_id = s.video_id
                WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id)
                  AND v.format = 'short' AND v.experiment_bucket LIKE 'short_%'
                GROUP BY v.experiment_bucket HAVING COUNT(*) >= 2
                ORDER BY avg_ret DESC LIMIT 1
            """).fetchone()
            if b_row:
                best_short_bucket = b_row[0]
        conn.close()
        print(f"0. Loaded real analytics context (top winners: {len(top_rows)}, winning bucket: {best_short_bucket})", flush=True)
    except Exception as e:
        print("0. Analytics DB read note:", e, flush=True)

# 2. CHECK FOR MANUALLY APPROVED SEQUELS IN growth_recommendations.json
approved_sequel = None
recs_path = "growth_recommendations.json"
if os.path.exists(recs_path):
    try:
        recs_data = json.load(open(recs_path, encoding="utf-8"))
        for item in recs_data.get("approved", []):
            if not item.get("produced") and item.get("format", "short") == MODE:
                approved_sequel = item
                item["produced"] = True
                json.dump(recs_data, open(recs_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
                print("0B. Producing manually approved sequel:", item.get("sequel_topic", item.get("parent_title")), flush=True)
                break
    except Exception as e:
        print("0B. Sequel queue note:", e, flush=True)

# 3. SET FORMAT & DATA-DRIVEN DURATION BUCKET
if MODE == "short":
    short_buckets = {
        "short_25_30s": ("68 words (strictly 25 to 30 seconds — ultra-fast punchy hook + single turning point)", 32.0),
        "short_35_40s": ("92 words (strictly 35 to 40 seconds — crisp story arc + sharp insight)", 42.0),
        "short_43_48s": ("115 words (strictly 43 to 48 seconds — full 7-beat emotional micro-story)", 50.0),
        "short_50_58s": ("138 words (strictly 50 to 58 seconds — deep biographical twist + loop ending)", 59.0)
    }
    bucket_keys = list(short_buckets.keys())
    # 50% exploitation of analytics-winning bucket + 50% controlled exploration across all 4 buckets
    if best_short_bucket in short_buckets and random.random() < 0.5:
        experiment_bucket = best_short_bucket
    else:
        experiment_bucket = bucket_keys[len(past_lines) % len(bucket_keys)]
    word_target, max_clip_sec = short_buckets[experiment_bucket]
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

sequel_directive = ""
if approved_sequel:
    pillar_name = approved_sequel.get("pillar", pillar_name)
    sequel_directive = f"\nAPPROVED SEQUEL BRIEF (MANDATORY): Create a brand-new, factually verified episode on '{approved_sequel.get('sequel_topic', '')}' building on why '{approved_sequel.get('parent_title', '')}' succeeded: {approved_sequel.get('story_outline', '')}\n"

analytics_directive = ""
if winning_hooks_context:
    analytics_directive += f"\nCHANNEL ANALYTICS WINNERS (Model your opening hook intensity & emotional tension on these top-retaining videos from this channel):\n{winning_hooks_context}\n"
if avoid_hooks_context:
    analytics_directive += f"\nLOW-RETENTION PATTERNS TO AVOID (Do NOT repeat these weak openings/angles):\n{avoid_hooks_context}\n"

client = genai.Client(api_key=GEMINI_API_KEY)
prompt = f"""You are the lead Telugu motivational storyteller and psychology researcher for the YouTube channel 'Khaleel The Motivation' (~6,970 subscribers).
MANDATORY CONTENT PILLAR: {chosen_pillar}
{sequel_directive}{analytics_directive}
Never repeat any topic or person from: {past_topics}

CRITICAL STORYTELLING & ACCURACY RULES:
- NEVER invent fake events, fake quotes, or fake statistics about real people. Use only verified, historically true facts.
- ZERO generic AI clichés (ban phrases like "Success is not final", "Believe in yourself", "In today's video").
- Build a 7-BEAT EMOTIONAL PROGRESSION in natural, powerful spoken Telugu:
  1. 0–3 SECONDS HOOK: Open with an emotionally raw moment, turning point, or piercing question modeled on our channel's highest-retaining winners.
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
- "top_badge": 2 to 3 ALL-CAPS English or Telugu hook words for Short top banner
- "thumb_text": punchy 3-word English or Telugu thumbnail text in ALL CAPS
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
