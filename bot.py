import os, time, json, random, sqlite3, asyncio, edge_tts
from gtts import gTTS
from google import genai
from hook_engine import generate_and_select_best_hook
from originality_check import check_and_log_script

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
MODE = os.environ.get("VIDEO_MODE", "short")
past_lines = [l.strip() for l in open("history.txt", encoding="utf-8").readlines() if l.strip()] if os.path.exists("history.txt") else []
past_topics = "\n".join(past_lines[-35:])

winning_hooks, avoid_hooks, best_bucket = "", "", None
if os.path.exists("analytics_history.db"):
    try:
        conn = sqlite3.connect("analytics_history.db")
        c = conn.cursor()
        fmt_q = MODE if MODE != "documentary" else "long"
        top_rows = c.execute("SELECT v.title, v.hook_line, s.avg_view_percentage, s.subs_gained FROM videos v JOIN snapshots s ON v.video_id = s.video_id WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id) AND v.format = ? AND s.views >= 50 ORDER BY (s.avg_view_percentage * 0.6 + s.subs_gained * 4.0) DESC LIMIT 5", (fmt_q,)).fetchall()
        winning_hooks = "\n".join(f"- {r[0]} (Retention: {r[2]}%, Subs: +{r[3]})" for r in top_rows)
        weak_rows = c.execute("SELECT v.title, s.avg_view_percentage FROM videos v JOIN snapshots s ON v.video_id = s.video_id WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id) AND v.format = ? AND s.views >= 50 ORDER BY s.avg_view_percentage ASC LIMIT 3", (fmt_q,)).fetchall()
        avoid_hooks = "\n".join(f"- {r[0]} (Retention: {r[1]}%)" for r in weak_rows)
        if MODE == "short":
            # Phase 5 Statistical Guardrail: Require >= 8 age-matched videos per bucket before shifting traffic
            b_row = c.execute("SELECT v.experiment_bucket, AVG(s.avg_view_percentage) as ar FROM videos v JOIN snapshots s ON v.video_id = s.video_id WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id) AND v.format = 'short' AND v.experiment_bucket LIKE 'short_%' GROUP BY v.experiment_bucket HAVING COUNT(*) >= 8 ORDER BY ar DESC LIMIT 1").fetchone()
            if b_row:
                best_bucket = b_row[0]
        conn.close()
    except Exception:
        pass

competitor_angles = ""
if os.path.exists("competitor_outliers.json"):
    try:
        comp_data = json.load(open("competitor_outliers.json", encoding="utf-8"))
        bps = [b for b in comp_data.get("viral_blueprints", []) if b.get("format") in (MODE, "short" if MODE == "short" else "long")]
        if bps:
            pick_bp = random.choice(bps)
            competitor_angles = f"Trigger={pick_bp.get('emotional_trigger')} | Hook Formula={pick_bp.get('hook_formula')} | Angle={pick_bp.get('original_story_angle')}"
    except Exception:
        pass

approved_sequel = None
if os.path.exists("growth_recommendations.json"):
    try:
        recs_data = json.load(open("growth_recommendations.json", encoding="utf-8"))
        for item in recs_data.get("approved", []):
            if not item.get("produced") and item.get("format", "short") == MODE:
                approved_sequel = item
                item["produced"] = True
                json.dump(recs_data, open("growth_recommendations.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
                break
    except Exception:
        pass

if MODE == "short":
    short_buckets = {
        "short_25_30s": ("68 words (25 to 30 seconds — ultra-fast hook + single turning point)", 32.0),
        "short_35_40s": ("92 words (35 to 40 seconds — crisp story arc + sharp insight)", 42.0),
        "short_43_48s": ("115 words (43 to 48 seconds — full 7-beat emotional micro-story)", 50.0),
        "short_50_58s": ("138 words (50 to 58 seconds — biographical twist + loop ending)", 59.0)
    }
    b_keys = list(short_buckets.keys())
    experiment_bucket = best_bucket if (best_bucket in short_buckets and random.random() < 0.5) else b_keys[len(past_lines) % len(b_keys)]
    word_target, max_clip_sec = short_buckets[experiment_bucket]
    extra_tag = " #Shorts"
elif MODE == "documentary":
    experiment_bucket, word_target, max_clip_sec, extra_tag = "sunday_documentary_8_10m", "1380 words (8.5 to 10 minutes — deep verified biography & psychological documentary)", 620.0, ""
else:
    experiment_bucket, word_target, max_clip_sec, extra_tag = "daily_long_5_6m", "880 words (5.5 to 6.5 minutes)", 420.0, ""

pillars = [
    ("Real-Life Comeback Biographies", "VERIFIED REAL-LIFE COMEBACK BIOGRAPHY (verified historical facts only; zero invented dialogue or thoughts)"),
    ("Psychology of Mental Toughness", "PSYCHOLOGY OF MENTAL TOUGHNESS & SILENT DISCIPLINE (rewiring pain, rejection, and loneliness into daily consistency)"),
    ("Middle-Class Struggle to Mastery", "MIDDLE-CLASS STRUGGLE TO SELF-MADE MASTERY (relatable Indian & global real-world turning point)"),
    ("Dark-to-Light Resilience", "DARK-TO-LIGHT RESILIENCE STORY (overcoming financial loss, self-doubt, or humiliation through one mindset shift)")
]
pillar_name, chosen_pillar = pillars[len(past_lines) % len(pillars)]
client = genai.Client(api_key=GEMINI_API_KEY)

best_hook_obj = generate_and_select_best_hook(client, pillar_name, competitor_angles or chosen_pillar, winning_hooks, avoid_hooks, MODE)
hook_directive = f"\nMANDATORY OPENING HOOK (Must open the script and deliver its exact promise): '{best_hook_obj['hook_telugu']}' (Promise: {best_hook_obj['core_promise']})\n" if best_hook_obj else ""
seq_note = f"\nAPPROVED SEQUEL BRIEF: {approved_sequel.get('sequel_topic', '')} — {approved_sequel.get('story_outline', '')}\n" if approved_sequel else ""
ana_note = (f"\nTOP CHANNEL WINNERS:\n{winning_hooks}\n" if winning_hooks else "") + (f"\nAVOID WEAK PATTERNS:\n{avoid_hooks}\n" if avoid_hooks else "")

pkg = None
for attempt in range(3):
    prompt = f"""You are the lead Telugu motivational storyteller for 'Khaleel The Motivation'.
MANDATORY PILLAR: {chosen_pillar}
{hook_directive}{seq_note}{ana_note}Never repeat: {past_topics}
RULES: Never invent fake facts, fake dialogues, or fake personal thoughts about real people. Zero generic AI quotes. Use a 7-BEAT EMOTIONAL PROGRESSION in natural spoken Telugu (0-3s opening hook, relatable 2 AM struggle, verified real story, deeper insight, practical lesson, earned emotional climax, memorable ending). Length: {word_target}. Short 5-to-7 word sentences separated by periods. NO headings, NO brackets, NO emojis in "script".
Return ONLY valid JSON with keys: "subject_name" (exact Wikipedia/Wikimedia name of real person featured or ""), "fact_check_notes" (1-sentence verified source summary), "pinned_question_telugu" (1 engaging Telugu discussion question for comments), "title_options" (list of 3 titles under 55 chars, no #Shorts), "thumbnail_concepts" (list of 3 visual+text concepts), "top_badge" (2-3 ALL-CAPS words), "thumb_text" (3 ALL-CAPS words), "description" (Telugu+English description with hashtags), "tags" (list of 12 SEO tags), "video_keywords" (list of 14 cinematic 2-word Pixabay queries), "script" (spoken Telugu script)."""

    for m in client.models.list():
        if "gemini" in m.name and "flash" in m.name and "image" not in m.name and "audio" not in m.name:
            try:
                raw = client.models.generate_content(model=m.name, contents=prompt).text
                cand_pkg = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
                ok_orig, _ = check_and_log_script(cand_pkg.get("title_options", [""])[0], cand_pkg.get("subject_name", ""), cand_pkg.get("script", ""), MODE)
                if ok_orig or attempt == 2:
                    pkg = cand_pkg
                    break
            except Exception:
                continue
    if pkg:
        break

if not pkg:
    raise RuntimeError("Gemini busy; will retry next scheduled run.")

titles = pkg.get("title_options", ["Khaleel The Motivation"])
meta_out = dict(subject_name=pkg.get("subject_name", "").strip(), fact_check_notes=pkg.get("fact_check_notes", ""), pinned_question_telugu=pkg.get("pinned_question_telugu", ""), hook_score=(best_hook_obj.get("total_score") if best_hook_obj else None), title=(titles[0] + extra_tag)[:95], title_options=titles, thumbnail_concepts=pkg.get("thumbnail_concepts", []), pillar=pillar_name, experiment_bucket=experiment_bucket, max_clip_sec=max_clip_sec, top_badge=pkg.get("top_badge", "MINDSET SHIFT"), description=pkg.get("description", ""), tags=pkg.get("tags", []), video_keywords=pkg.get("video_keywords", []), mode=MODE, script=pkg.get("script", ""), thumb_text=pkg.get("thumb_text", "RISE AGAIN"))
json.dump(meta_out, open("video_meta.json", "w", encoding="utf-8"), ensure_ascii=False)

async def try_tts(txt, v):
    comm = edge_tts.Communicate(txt, v, rate="+2%")
    timings = []
    with open("voice.mp3", "wb") as f:
        async for ch in comm.stream():
            ctype = ch.get("type")
            if ctype == "audio":
                f.write(ch.get("data"))
            elif ctype in ("WordBoundary", "SentenceBoundary"):
                start_s = ch.get("offset", 0) / 10_000_000.0
                dur_s = ch.get("duration", 0) / 10_000_000.0
                timings.append({"type": ctype, "text": ch.get("text", ""), "start": round(start_s, 3), "end": round(start_s + dur_s, 3)})
    json.dump(timings, open("word_timings.json", "w", encoding="utf-8"), ensure_ascii=False)
    return len(timings)

script_text = pkg.get("script", "")
ok = False
for v_name in ["te-IN-MohanNeural", "te-IN-ShrutiNeural"]:
    for _ in range(2):
        try:
            w_cnt = asyncio.run(try_tts(script_text, v_name))
            if os.path.exists("voice.mp3") and os.path.getsize("voice.mp3") > 10000:
                print(f"1. Generated Telugu voiceover ({experiment_bucket}, {w_cnt} boundary timestamps) with {v_name}", flush=True)
                ok = True; break
        except Exception:
            time.sleep(2)
    if ok: break
if not ok:
    gTTS(text=script_text, lang="te").save("voice.mp3")
