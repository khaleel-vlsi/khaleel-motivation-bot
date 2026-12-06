import os, re, json
from datetime import datetime, timezone

ARCHIVE_PATH = "script_archive.jsonl"
LOG_PATH = "originality_audit.jsonl"

BANNED_CLICHES = [
    "success is not final", "believe in yourself", "never give up on your dreams",
    "in today's video", "welcome back to", "subscribe to our channel"
]

def tokenize(text):
    return set(re.findall(r"[\w\u0c00-\u0c7f]{3,}", (text or "").lower()))

def check_and_log_script(title, subject_name, script_text, mode):
    past_entries = []
    if os.path.exists(ARCHIVE_PATH):
        for line in open(ARCHIVE_PATH, encoding="utf-8"):
            if line.strip():
                past_entries.append(json.loads(line))
    recent_100 = past_entries[-100:]

    new_tokens = tokenize(script_text)
    new_hook = script_text.split(".")[0].strip() if script_text else ""
    new_hook_tokens = tokenize(new_hook)

    max_sim = 0.0
    repeated_phrases = []
    warnings = []

    if subject_name:
        past_subjects = {e.get("subject_name", "").lower() for e in recent_100 if e.get("subject_name")}
        if subject_name.lower() in past_subjects:
            warnings.append(f"Subject '{subject_name}' already covered in last 100 videos")

    for cl in BANNED_CLICHES:
        if cl in script_text.lower():
            warnings.append(f"Generic cliché detected: '{cl}'")

    for entry in recent_100:
        old_tokens = tokenize(entry.get("script", ""))
        if new_tokens and old_tokens:
            jaccard = len(new_tokens & old_tokens) / max(len(new_tokens | old_tokens), 1)
            if jaccard > max_sim:
                max_sim = jaccard
        old_hook_tokens = tokenize(entry.get("hook", ""))
        if new_hook_tokens and old_hook_tokens:
            h_sim = len(new_hook_tokens & old_hook_tokens) / max(len(new_hook_tokens | old_hook_tokens), 1)
            if h_sim > 0.55:
                repeated_phrases.append(entry.get("hook", "")[:80])

    similarity_pct = round(max_sim * 100, 1)
    penalty = len(warnings) * 15 + len(repeated_phrases) * 10 + int(similarity_pct * 0.8)
    originality_score = max(0, min(100, 100 - penalty))
    passed = (originality_score >= 72 and not any("already covered" in w for w in warnings))

    audit_rec = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "title": title,
        "subject_name": subject_name,
        "mode": mode,
        "similarity_score": similarity_pct,
        "originality_score": originality_score,
        "repeated_phrases": repeated_phrases[:3],
        "warnings": warnings,
        "status": "APPROVED" if passed else "REJECTED_RETRY"
    }
    with open(LOG_PATH, "a", encoding="utf-8") as lf:
        lf.write(json.dumps(audit_rec, ensure_ascii=False) + "\n")

    if passed:
        with open(ARCHIVE_PATH, "a", encoding="utf-8") as af:
            af.write(json.dumps({
                "timestamp": audit_rec["timestamp"],
                "title": title,
                "subject_name": subject_name,
                "hook": new_hook,
                "script": script_text
            }, ensure_ascii=False) + "\n")

    print(f"1B. Originality Check: {originality_score}/100 (Max Similarity: {similarity_pct}%) -> {audit_rec['status']}", flush=True)
    return passed, audit_rec
