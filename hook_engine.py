import os, json
from google import genai

MIN_HOOK_SCORE = 78

def get_active_models(client):
    preferred = ["models/gemini-3.5-flash-lite", "models/gemini-3.5-flash", "models/gemini-3.0-flash"]
    discovered = [m.name for m in client.models.list() if "gemini" in m.name and "flash" in m.name and "2.5" not in m.name and "image" not in m.name and "audio" not in m.name]
    seen, out = set(), []
    for name in preferred + discovered:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out

def generate_and_select_best_hook(client, pillar_name, topic_context, winning_hooks, avoid_hooks, mode="short"):
    prompt = f"""You are an elite Telugu motivational hook architect for 'Khaleel The Motivation'.
PILLAR: {pillar_name}
CONTEXT: {topic_context}
CHANNEL TOP-RETAINING HOOKS:
{winning_hooks or 'None yet'}
WEAK HOOKS TO AVOID:
{avoid_hooks or 'None yet'}

TASK: Generate 5 distinct spoken Telugu opening hooks (each strictly 8 to 16 words, punchy, natural spoken Telugu, zero greetings like 'Namaskaram', zero generic AI clichés, zero fake suspense).
Score each hook from 0 to 100 across 8 dimensions: curiosity, emotional_impact, specificity, telugu_naturalness, immediate_clarity, story_relevance, audience_relatability, promise_delivery_consistency.

Return ONLY valid JSON:
- "candidates": list of 5 objects, each with:
  - "hook_telugu": spoken Telugu hook sentence
  - "core_promise": what the story must deliver so the hook is 100% honest
  - "total_score": integer 0 to 100
  - "rejection_reason": "" if valid, or reason if cliché/misleading"""

    for model_name in get_active_models(client):
        try:
            raw = client.models.generate_content(model=model_name, contents=prompt).text
            data = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
            cands = [c for c in data.get("candidates", []) if not c.get("rejection_reason")]
            if cands:
                cands.sort(key=lambda x: int(x.get("total_score", 0)), reverse=True)
                best = cands[0]
                if int(best.get("total_score", 0)) >= MIN_HOOK_SCORE:
                    print(f"0D. Selected winning Telugu hook ({model_name}, Score: {best['total_score']}/100): {best['hook_telugu']}", flush=True)
                    return best
        except Exception:
            continue
    return None
