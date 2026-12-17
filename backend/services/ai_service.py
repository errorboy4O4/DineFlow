import os
import json
import logging
import requests
import re
import time
import random


logger = logging.getLogger(__name__)

# Free-tier friendly defaults; override with GEMINI_MODEL / GEMINI_FALLBACK_MODELS.
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
DEFAULT_GEMINI_FALLBACKS = ("gemini-3.5-flash-lite", "gemini-3.5-flash")
# Override with CLAUDE_MODEL / CLAUDE_FALLBACK_MODELS.
DEFAULT_CLAUDE_MODEL = "claude-sonnet-5-5"
DEFAULT_CLAUDE_FALLBACKS = ("claude-haiku-5-5",)

_PLACEHOLDER_KEY = re.compile(r"^(your|enter)[\s_-]|api[\s_-]?key[\s_-]?here|placeholder", re.IGNORECASE)


def _real_key(env_name: str) -> str:
    """The key from the environment, or '' when it is missing or still template text."""
    v = (os.environ.get(env_name) or "").strip().strip('"').strip("'")
    return "" if (not v or _PLACEHOLDER_KEY.search(v)) else v


def _gemini_cfg():
    api_key = _real_key('GOOGLE_GEMINI_API_KEY')
    model = (os.environ.get('GEMINI_MODEL') or DEFAULT_GEMINI_MODEL).strip()
    if not api_key:
        raise RuntimeError('GOOGLE_GEMINI_API_KEY not configured. Add your API key to the .env file.')
    return api_key, model


def _gemini_error_message(data: dict) -> str:
    msg = None
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            msg = err.get("message")
        elif isinstance(err, str):
            msg = err
    return (msg or "").strip()


def _gemini_model_candidates(primary_model: str) -> list:
    """
    Primary model is tried first. If it fails with a retryable error, we retry with backoff
    and then fall back to other models.

    Env override: GEMINI_FALLBACK_MODELS="model-a,model-b"
    """
    primary = (primary_model or "").strip()
    env_raw = os.environ.get("GEMINI_FALLBACK_MODELS")
    # Respect "use this model" by default: no fallback unless explicitly configured.
    if env_raw is None:
        fallbacks = list(DEFAULT_GEMINI_FALLBACKS)
    else:
        env = (env_raw or "").strip()
        fallbacks = [m.strip() for m in env.split(",") if m and m.strip()] if env else []

    out = []
    for m in [primary] + (fallbacks or []):
        m = (m or "").strip()
        if not m:
            continue
        if m in out:
            continue
        out.append(m)
    return out


def _failure_action(status_code: int, message: str) -> str:
    """What to do after a failed AI request: 'next_model', 'retry' or 'fail'.

    Quota / rate limits and unavailable models move straight to the next model (another model
    has its own quota, so waiting only delays the customer). Temporary server trouble is retried
    once. Anything else (bad key, bad request) fails this provider.
    """
    try:
        sc = int(status_code or 0)
    except Exception:
        sc = 0
    m = (message or "").lower()
    if sc == 429 or "quota" in m or ("resource" in m and "exhaust" in m) or ("rate" in m and "limit" in m):
        return "next_model"
    if sc == 404 or "not found" in m or "no longer available" in m or "not supported" in m or "unknown model" in m:
        return "next_model"
    if sc == 400 and "model" in m and ("invalid" in m or "not" in m):
        return "next_model"
    if sc in (408, 425, 500, 502, 503, 504, 529) or "overloaded" in m or "high demand" in m or "try again" in m:
        return "retry"
    return "fail"


def _with_thinking_level(req: dict, model: str) -> dict:
    """Limit "thinking" on Gemini 3+ models.

    Their thinking tokens count against maxOutputTokens: with default thinking, most of the
    budget went to thoughts and the JSON answer was cut off (finishReason MAX_TOKENS).
    These calls only produce short structured JSON, so a low level is enough.
    Override with GEMINI_THINKING_LEVEL (minimal | low | medium | high); older models are left as-is.
    """
    if not str(model or "").startswith("gemini-3"):
        return req
    level = (os.environ.get("GEMINI_THINKING_LEVEL") or "low").strip().lower()
    gen = dict((req or {}).get("generationConfig") or {})
    if "thinkingConfig" in gen or not level:
        return req
    gen["thinkingConfig"] = {"thinkingLevel": level}
    return {**req, "generationConfig": gen}


def _gemini_generate_content(req: dict, *, api_key: str, primary_model: str, timeout: int = 120) -> tuple[dict, str]:
    """
    Call Gemini generateContent with retries + model fallback.
    Returns: (response_json, used_model)
    """
    models = _gemini_model_candidates(primary_model)
    if not models:
        raise RuntimeError("No GEMINI_MODEL configured")

    per_model_attempts = 2
    last_err = None

    for model in models:
        req_m = _with_thinking_level(req, model)
        # Key goes in a header, not the URL, so it can never end up in an error message or log.
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
        for attempt in range(per_model_attempts):
            try:
                r = requests.post(url, headers=headers, json=req_m, timeout=timeout)
            except requests.RequestException as e:
                last_err = RuntimeError(f"Gemini request failed ({type(e).__name__})")
                time.sleep(0.5 + random.random() * 0.25)
                continue

            try:
                data = r.json()
            except Exception:
                data = None

            if r.status_code < 400:
                return (data or {}), model

            msg = _gemini_error_message(data or {})
            last_err = RuntimeError(msg or f"AI request failed ({r.status_code})")
            action = _failure_action(r.status_code, msg)
            logger.warning("Gemini model %s failed (%s, %s): %s", model, r.status_code, action, (msg or "")[:160])
            if action == "next_model":
                break
            if action == "fail":
                raise last_err
            time.sleep(0.6 + random.random() * 0.3)

    raise last_err or RuntimeError("AI request failed")


def _anthropic_cfg():
    api_key = _real_key("ANTHROPIC_API_KEY")
    model = (os.environ.get("CLAUDE_MODEL") or DEFAULT_CLAUDE_MODEL).strip()
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not configured. Add it to the .env file.")
    return api_key, model


def _anthropic_error_message(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    err = data.get("error")
    if isinstance(err, dict):
        return str(err.get("message") or "").strip()
    return str(data.get("message") or "").strip()


def _extract_anthropic_text(resp_json: dict) -> str:
    """
    Extract text from Anthropic Messages API response.
    """
    if not isinstance(resp_json, dict):
        return ""
    blocks = resp_json.get("content")
    if not isinstance(blocks, list):
        return ""
    out = []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            out.append(b.get("text"))
    return "".join(out).strip()


def _anthropic_model_candidates(primary_model: str) -> list:
    """
    Try configured CLAUDE_MODEL first, then optional fallbacks.
    Env override: CLAUDE_FALLBACK_MODELS="model-a,model-b"
    """
    primary = (primary_model or "").strip()
    env_raw = os.environ.get("CLAUDE_FALLBACK_MODELS")
    if env_raw is None:
        fallbacks = list(DEFAULT_CLAUDE_FALLBACKS)
    else:
        env = (env_raw or "").strip()
        fallbacks = [m.strip() for m in env.split(",") if m and m.strip()] if env else []

    out = []
    for m in [primary] + (fallbacks or []):
        m = (m or "").strip()
        if not m:
            continue
        if m in out:
            continue
        out.append(m)
    return out


def _anthropic_generate_text(
    prompt: str,
    *,
    api_key: str,
    model: str,
    temperature: float = 0.2,
    max_tokens: int = 1200,
    system: str | None = None,
    timeout: int = 120,
) -> tuple[str, str]:
    """
    Call Anthropic Messages API with retries.
    Returns: (text, used_model)
    """
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }

    req = {
        "model": model,
        "max_tokens": int(max_tokens or 1200),
        "temperature": float(temperature or 0.2),
        "messages": [{"role": "user", "content": str(prompt or "")}],
    }
    if system:
        req["system"] = str(system)

    models = _anthropic_model_candidates(model)
    if not models:
        raise RuntimeError("No CLAUDE_MODEL configured")

    attempts = 2
    last_err = None

    for m in models:
        req["model"] = m
        for attempt in range(attempts):
            try:
                r = requests.post(url, headers=headers, json=req, timeout=timeout)
            except requests.RequestException as e:
                last_err = RuntimeError(f"Anthropic request failed ({type(e).__name__})")
                time.sleep(0.5 + random.random() * 0.25)
                continue

            try:
                data = r.json()
            except Exception:
                data = None

            if r.status_code < 400:
                return _extract_anthropic_text(data or {}), m

            msg = _anthropic_error_message(data or {})
            last_err = RuntimeError(msg or f"AI request failed ({r.status_code})")
            action = _failure_action(r.status_code, msg)
            logger.warning("Claude model %s failed (%s, %s): %s", m, r.status_code, action, (msg or "")[:160])
            if action == "next_model":
                break
            if action == "fail":
                raise last_err
            time.sleep(0.6 + random.random() * 0.3)

    raise last_err or RuntimeError("AI request failed")


def _ai_provider() -> str:
    p = (os.environ.get("AI_PROVIDER") or "").strip().lower()
    if p in ("gemini", "anthropic"):
        return p
    if _real_key("ANTHROPIC_API_KEY") and not _real_key("GOOGLE_GEMINI_API_KEY"):
        return "anthropic"
    return "gemini"


_PROVIDER_KEYS = {"gemini": "GOOGLE_GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}


def ai_provider_chain() -> list:
    """Providers to try in order: AI_PROVIDER first, then the other one, if each has a real key.

    With no usable key at all, the primary is returned anyway so its "not configured" error surfaces.
    """
    primary = _ai_provider()
    order = [primary] + [p for p in ("gemini", "anthropic") if p != primary]
    ready = [p for p in order if _real_key(_PROVIDER_KEYS[p])]
    return ready or [primary]


def _extract_output_text(resp_json: dict) -> str:
    """Extract text from Google Gemini API response."""
    if isinstance(resp_json, dict):
        # Handle Gemini generateContent response
        candidates = resp_json.get('candidates')
        if isinstance(candidates, list) and len(candidates) > 0:
            candidate = candidates[0]
            if isinstance(candidate, dict):
                content = candidate.get('content')
                if isinstance(content, dict):
                    parts = content.get('parts')
                    if isinstance(parts, list) and len(parts) > 0:
                        texts = []
                        for part in parts:
                            if not isinstance(part, dict):
                                continue
                            text = part.get('text')
                            if isinstance(text, str) and text:
                                texts.append(text)
                        joined = "".join(texts).strip()
                        if joined:
                            return joined
    
    return ""


def _strip_code_fences(s: str) -> str:
    s = (s or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _normalize_quotes(s: str) -> str:
    # Normalize smart quotes to plain quotes to improve JSON parsing.
    return (
        (s or "")
        .replace("“", '"')
        .replace("”", '"')
        .replace("„", '"')
        .replace("‟", '"')
        .replace("’", "'")
        .replace("‘", "'")
    )


def _close_open_string_and_escape_newlines(s: str) -> str:
    """
    Best-effort repair: if the model output is truncated inside a JSON string,
    close the string and escape raw newlines inside strings.
    """
    out = []
    in_str = False
    esc = False

    for ch in (s or ""):
        if in_str:
            if esc:
                out.append(ch)
                esc = False
                continue
            if ch == "\\":
                out.append(ch)
                esc = True
                continue
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                # drop CR
                continue
            if ch == '"':
                in_str = False
                out.append(ch)
                continue
            out.append(ch)
            continue

        # not in string
        if ch == '"':
            in_str = True
            out.append(ch)
            continue
        out.append(ch)

    if in_str:
        out.append('"')

    return "".join(out)


def _repair_jsonish(s: str) -> str:
    s = _normalize_quotes(_strip_code_fences(s))

    if not s.startswith("{"):
        start = s.find("{")
        if start != -1:
            s = s[start:]
    if not s.endswith("}"):
        end = s.rfind("}")
        if end != -1:
            s = s[: end + 1]

    # Replace invalid placeholder ellipsis like: "ingredient_id": ...
    s = re.sub(r":\s*\.\.\.\s*([,\}\]])", r": null\1", s)
    s = re.sub(r"\.\.\.", "null", s)

    # Escape newlines inside strings and close open strings if truncated.
    s = _close_open_string_and_escape_newlines(s)

    # Remove trailing commas
    s = re.sub(r",\s*([}\]])", r"\1", s)
    return s.strip()


def _loads_json_best_effort(text: str) -> dict:
    text = (text or "").strip()
    if not text:
        raise RuntimeError("AI returned an empty response")

    cleaned = _repair_jsonish(text)
    try:
        obj = json.loads(cleaned)
        if not isinstance(obj, dict):
            raise RuntimeError("AI JSON was not an object")
        return obj
    except json.JSONDecodeError:
        t = cleaned
        if t.count("{") > t.count("}"):
            t = t + ("}" * (t.count("{") - t.count("}")))
        if t.count("[") > t.count("]"):
            t = t + ("]" * (t.count("[") - t.count("]")))
        # If still inside a JSON string after balancing braces, close it.
        t = _close_open_string_and_escape_newlines(t)
        t = re.sub(r",\s*([}\]])", r"\1", t)
        obj = json.loads(t)
        if not isinstance(obj, dict):
            raise RuntimeError("AI JSON was not an object")
        return obj


def _extract_recipe_fallback(text: str, default_category: str = "") -> dict:
    """
    If the model returns invalid JSON, try to salvage the key fields from the text
    so the API can still proceed using server-side ingredient fallbacks.
    """
    raw = (text or "").strip()

    def _grab_str(key: str) -> str:
        # Match "key": "value" (very forgiving; works even if JSON is broken elsewhere)
        m = re.search(rf'"{re.escape(key)}"\s*:\s*"([^"]+)"', raw, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
        return ""

    name = _grab_str("name") or "Custom Dish"
    category = _grab_str("category") or (default_category or "")
    description = _grab_str("description") or ""

    # Ingredients are optional here; caller will map/fallback if empty.
    ingredients = []

    return {
        "name": name,
        "category": category,
        "description": description,
        "ingredients": ingredients,
        "ai_parse_fallback": True,
    }


def get_available_ingredients():
    """Get list of available ingredients from database."""
    try:
        from models import Ingredient
        try:
            ingredients = Ingredient.query.filter_by(is_active=True).all()
        except Exception:
            # Backward-compatible with older DBs that may not have ingredients.is_active
            ingredients = Ingredient.query.all()
        out = []
        for ing in (ingredients or []):
            if not ing or not getattr(ing, "name", None):
                continue
            out.append({"id": ing.id, "name": ing.name, "unit": getattr(ing, "unit", "")})
        return out
    except Exception:
        return []


# The restaurant's menu categories (same as the seeded menu and the AI screen's dropdown).
MENU_CATEGORIES = ("Main Course", "Starter", "Breads", "Beverages", "Desserts", "Sides", "Thali")


def normalize_category(value) -> str:
    """Map an AI/client category to one of MENU_CATEGORIES ('' if it matches none).

    Tolerates case, spacing and singular/plural ("dessert", "Starters", "main course").
    """
    def key(v):
        k = re.sub(r"[^a-z]", "", str(v or "").lower())
        return k[:-1] if k.endswith("s") else k
    wanted = key(value)
    if not wanted:
        return ""
    for c in MENU_CATEGORIES:
        if key(c) == wanted:
            return c
    return ""


def _category_rules(selected: str) -> str:
    return (
        f'The customer selected the category "{selected}", but treat it only as a hint. '
        'The customer\'s request comes first: if the request clearly describes a different kind of dish '
        '(for example a curry when "Beverages" was selected), make what the request asks for and set '
        '"category" to the category that really fits it.\n'
        f'"category" MUST be exactly one of: {", ".join(MENU_CATEGORIES)}.\n'
    )


def generate_custom_dish_recipe(payload: dict) -> dict:
    """Generate a custom dish recipe, falling back to the next provider if one fails.

    A food/non-food refusal ({"error": ...}) is a real answer and is returned as-is. A reply with
    no ingredients is kept only if no other provider does better.
    """
    best, last_err = None, None
    for provider in ai_provider_chain():
        try:
            result = _recipe_with_provider(payload, provider)
        except Exception as e:
            last_err = e
            logger.warning("Custom dish recipe via %s failed, trying next provider: %s", provider, str(e)[:160])
            continue
        if not isinstance(result, dict) or result.get("error") or result.get("ingredients"):
            return result
        best = best or result
    if best is not None:
        return best
    raise last_err or RuntimeError("AI request failed")


def generate_custom_dish_steps(payload: dict, normalized_ingredients: list) -> dict:
    """Generate chef-ready steps, falling back to the next provider if one fails or returns too few."""
    best, last_err = None, None
    for provider in ai_provider_chain():
        try:
            result = _steps_with_provider(payload, normalized_ingredients, provider)
        except Exception as e:
            last_err = e
            logger.warning("Custom dish steps via %s failed, trying next provider: %s", provider, str(e)[:160])
            continue
        if len(result.get("steps") or []) >= 4:
            return result
        best = best or result
    if best is not None:
        return best
    raise last_err or RuntimeError("AI request failed")


def _recipe_with_provider(payload: dict, provider: str) -> dict:
    """Generate a custom dish recipe with one provider (gemini or anthropic)."""

    category = (payload or {}).get('category') or ''
    user_prompt = (payload or {}).get('prompt') or ''

    # Get available ingredients
    available_ingredients = get_available_ingredients()
    ingredient_list = '\n'.join([f"- {ing['id']}: {ing['name']} ({ing['unit']})" for ing in available_ingredients[:60]])
    
    if not ingredient_list:
        ingredient_list = "- Rice\n- Oil\n- Salt\n- Spices"

    prompt = (
        'You are a professional chef. Create a custom dish.\n\n'
        f'Request: {user_prompt}\n'
        + _category_rules(category) + '\n'
        'If the request is NOT about food/drink/recipes, return ONLY this JSON and nothing else:\n'
        '{ "error": "I don\\u0027t have any knowledge in this field. Ask me anything you want to eat." }\n\n'
        'Servings: 1 person only.\n'
        'Use ONLY these ingredients.\n'
        'IMPORTANT: Use ingredient names EXACTLY as written in the list (no synonyms, no spelling changes).\n'
        'IMPORTANT: Use the unit EXACTLY as written in the list for each ingredient.\n'
        'IMPORTANT: Include "ingredient_id" for every ingredient (numeric id from the list).\n'
        'IMPORTANT: Never use "..." or placeholders. Output valid JSON only.\n'
        'Keep ingredients 6-12 items.\n'
        f'{ingredient_list}\n\n'
        'Return ONLY this JSON:\n'
        '{\n'
        '  "name": "Dish Name",\n'
        '  "category": "one of the categories above",\n'
        '  "description": "Short vivid appetizing description (max 160 chars)",\n'
        '  "ingredients": [{"ingredient_id": ID, "name": "X", "qty": N, "unit": "unit"}]\n'
        '}'
    )

    text = ""
    if provider == "anthropic":
        api_key, model = _anthropic_cfg()
        text, _used_model = _anthropic_generate_text(
            prompt,
            api_key=api_key,
            model=model,
            temperature=0.35,
            max_tokens=1400,
            timeout=120,
        )
    else:
        api_key, model = _gemini_cfg()
        req = {
            'contents': [
                {
                    'parts': [
                        {'text': prompt}
                    ]
                }
            ],
            'generationConfig': {
                'temperature': 0.4,
                'maxOutputTokens': 1400,
                # Ask API for JSON response when supported (safe no-op otherwise).
                'responseMimeType': 'application/json',
            }
        }
        data, _used_model = _gemini_generate_content(req, api_key=api_key, primary_model=model, timeout=120)
        text = _extract_output_text(data or {})

    try:
        return _loads_json_best_effort(text)
    except Exception as e:
        # Retry once with stricter prompt; this often fixes invalid JSON (e.g., "ingredient_id": ...).
        retry_prompt = (
            'Return ONLY valid JSON for a dish. No extra text.\n'
            f'Request: {user_prompt}\n'
            + _category_rules(category) +
            'If the request is NOT about food/drink/recipes, return ONLY:\n'
            '{ "error": "I don\\u0027t have any knowledge in this field. Ask me anything you want to eat." }\n'
            'Rules:\n'
            '- Servings: 1 person only.\n'
            '- Use only ingredients from the list.\n'
            '- Every ingredient MUST have ingredient_id (numeric).\n'
            '- Use the unit EXACTLY as written in the list.\n'
            '- Never use "..." or placeholders.\n'
            '- Ingredients 6-10 items.\n\n'
            f'{ingredient_list}\n\n'
            'JSON schema:\n'
            '{ "name": "...", "category": "<one of the categories above>", "description": "...",'
            ' "ingredients":[{"ingredient_id":1,"name":"...","qty":1,"unit":"..."}] }'
        )

        retry_req = {
            'contents': [{'parts': [{'text': retry_prompt}]}],
            'generationConfig': {
                'temperature': 0.2,
                'maxOutputTokens': 1200,
                'responseMimeType': 'application/json',
            }
        }

        retry_text = ""
        if provider == "anthropic":
            try:
                retry_text, _retry_model = _anthropic_generate_text(
                    retry_prompt,
                    api_key=api_key,
                    model=model,
                    temperature=0.2,
                    max_tokens=1200,
                    timeout=120,
                )
            except Exception:
                raise RuntimeError(str(e))
        else:
            try:
                retry_data, _retry_model = _gemini_generate_content(retry_req, api_key=api_key, primary_model=model, timeout=120)
            except Exception:
                raise RuntimeError(str(e))
            retry_text = _extract_output_text(retry_data or {})
        try:
            return _loads_json_best_effort(retry_text)
        except Exception:
            # Don't hard-fail the customer flow on occasional invalid JSON.
            # We salvage name/category/description and let the API layer fall back
            # to deterministic inventory ingredients.
            return _extract_recipe_fallback(retry_text or text or "", default_category=str(category or ""))


def _steps_with_provider(payload: dict, normalized_ingredients: list, provider: str) -> dict:
    """
    Generate chef-ready steps for a custom dish with one provider.
    This is intentionally separated from generate_custom_dish_recipe so we can
    generate steps after server-side normalization to 1-serving quantities.

    Returns: { "steps": [...], "notes": "..." }
    """
    if provider == "anthropic":
        api_key, model = _anthropic_cfg()
    else:
        api_key, model = _gemini_cfg()

    name = str((payload or {}).get("name") or "Custom Dish").strip()
    category = str((payload or {}).get("category") or "").strip()
    user_prompt = str((payload or {}).get("prompt") or (payload or {}).get("description") or "").strip()

    # Format ingredients exactly as the kitchen should use them.
    lines = []
    for r in (normalized_ingredients or []):
        if not isinstance(r, dict):
            continue
        n = str(r.get("name") or "").strip()
        u = str(r.get("unit") or "").strip()
        q = r.get("qty")
        try:
            q = float(q)
        except Exception:
            continue
        if not n or q <= 0:
            continue
        # Keep qty readable (avoid long floats).
        q_s = f"{q:.3f}".rstrip("0").rstrip(".")
        lines.append(f"- {n}: {q_s} {u}".strip())

    if not lines:
        raise RuntimeError("No ingredients available to generate steps")

    ingredient_block = "\n".join(lines[:20])

    prompt = (
        "You are a professional chef.\n"
        "Write a detailed, step-by-step cooking method for 1 person.\n"
        f"Dish name: {name}\n"
        f"Category: {category}\n"
        f"Customer request: {user_prompt}\n\n"
        "Use ONLY these ingredients and amounts (do not add anything else):\n"
        f"{ingredient_block}\n\n"
        "Rules:\n"
        "- Steps must clearly say WHEN to add each ingredient.\n"
        "- Mention every ingredient name EXACTLY as written at least once.\n"
        "- Steps: 7 to 10.\n"
        "- Keep each step to 1 short sentence (max 120 characters).\n"
        "- Do NOT use double quotes inside step text.\n"
        "- Output ONLY valid JSON.\n\n"
        "Return ONLY this JSON:\n"
        '{ "steps": ["..."], "notes": "..." }'
    )

    text = ""
    if provider == "anthropic":
        text, _used_model = _anthropic_generate_text(
            prompt,
            api_key=api_key,
            model=model,
            temperature=0.25,
            max_tokens=1200,
            timeout=120,
        )
    else:
        req = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.25,
                "maxOutputTokens": 1200,
                "responseMimeType": "application/json",
            },
        }
        data, _used_model = _gemini_generate_content(req, api_key=api_key, primary_model=model, timeout=120)
        text = _extract_output_text(data or {})

    def _steps_from_loose_text(t: str):
        t = _normalize_quotes(_strip_code_fences(t or ""))
        lines = [ln.strip() for ln in t.splitlines() if ln.strip()]

        out = []
        for ln in lines:
            m = re.match(r"^(?:step\\s*)?(\\d{1,2})[\\).:\\-]\\s*(.+)$", ln, flags=re.IGNORECASE)
            if m:
                out.append(m.group(2).strip())
        if len(out) >= 4:
            return out[:12]

        out = []
        for ln in lines:
            m = re.match(r"^[-•*]\\s+(.+)$", ln)
            if m:
                out.append(m.group(1).strip())
        if len(out) >= 4:
            return out[:12]

        # As a last resort, try to pull quoted strings (common when JSON is almost correct).
        quoted = re.findall(r"\"([^\"]{6,})\"", t)
        quoted = [q.strip() for q in quoted if q and q.strip()]
        # Filter obvious keys/schema fragments
        quoted = [q for q in quoted if q.lower() not in ("steps", "notes")]
        # Keep sentences that look like instructions.
        quoted = [q for q in quoted if re.search(r"\\b(add|mix|cook|heat|stir|boil|fry|serve|simmer|whisk|knead)\\b", q, flags=re.IGNORECASE)]
        if quoted:
            return quoted[:12]
        return []

    obj = None
    try:
        obj = _loads_json_best_effort(text)
    except Exception:
        obj = None

    steps = obj.get("steps") if isinstance(obj, dict) else None
    steps_list = [s.strip() for s in steps if isinstance(s, str) and s.strip()] if isinstance(steps, list) else []
    notes = obj.get("notes") if isinstance(obj, dict) else ""
    if not isinstance(notes, str):
        notes = ""

    # Retry with stricter instructions if parse failed or steps look incomplete.
    if len(steps_list) < 4:
        retry_prompt = (
            "Return ONLY valid JSON. No extra text.\n"
            f"Dish name: {name}\n"
            f"Category: {category}\n"
            f"Customer request: {user_prompt}\n\n"
            "Use ONLY these ingredients and amounts (do not add anything else):\n"
            f"{ingredient_block}\n\n"
            "Rules:\n"
            "- 1 person serving.\n"
            "- Steps: 7 to 10.\n"
            "- Keep each step to 1 short sentence (max 120 characters).\n"
            "- Mention every ingredient name EXACTLY as written at least once.\n"
            "- Do NOT use double quotes inside step text.\n"
            "- Output must be STRICT JSON with double quotes for keys/strings.\n\n"
            'JSON schema: { "steps": ["..."], "notes": "..." }'
        )

        retry_req = {
            "contents": [{"parts": [{"text": retry_prompt}]}],
            "generationConfig": {
                "temperature": 0.15,
                "maxOutputTokens": 1100,
                "responseMimeType": "application/json",
            },
        }

        try:
            if provider == "anthropic":
                retry_text, _retry_model = _anthropic_generate_text(
                    retry_prompt,
                    api_key=api_key,
                    model=model,
                    temperature=0.15,
                    max_tokens=1100,
                    timeout=120,
                )
            else:
                retry_data, _retry_model = _gemini_generate_content(retry_req, api_key=api_key, primary_model=model, timeout=120)
                retry_text = _extract_output_text(retry_data or {})
            try:
                obj2 = _loads_json_best_effort(retry_text)
                s2 = obj2.get("steps") if isinstance(obj2, dict) else None
                steps_list = [s.strip() for s in s2 if isinstance(s, str) and s.strip()] if isinstance(s2, list) else []
                n2 = obj2.get("notes") if isinstance(obj2, dict) else ""
                if isinstance(n2, str) and n2.strip():
                    notes = n2.strip()
            except Exception:
                # Try to salvage steps from whatever the model returned.
                steps_list = _steps_from_loose_text(retry_text or "")
        except Exception:
            # Even if the API rejected the call, salvage from the first response if possible.
            steps_list = steps_list or _steps_from_loose_text(text or "")

    # Final fallback: ask for plain-text numbered steps and parse them.
    if len(steps_list) < 4:
        text_prompt = (
            "Write cooking steps for 1 person.\n"
            f"Dish name: {name}\n"
            f"Category: {category}\n"
            f"Customer request: {user_prompt}\n\n"
            "Use ONLY these ingredients and amounts:\n"
            f"{ingredient_block}\n\n"
            "Output format:\n"
            "1. ...\n2. ...\n3. ...\n"
            "Rules:\n"
            "- 7 to 10 lines.\n"
            "- Mention every ingredient name EXACTLY as written at least once.\n"
            "- Keep each line short.\n"
            "- No JSON, no quotes, no extra text."
        )

        text_req = {
            "contents": [{"parts": [{"text": text_prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 900},
        }

        try:
            if provider == "anthropic":
                ttext, _td_model = _anthropic_generate_text(
                    text_prompt,
                    api_key=api_key,
                    model=model,
                    temperature=0.2,
                    max_tokens=900,
                    timeout=120,
                )
            else:
                td, _td_model = _gemini_generate_content(text_req, api_key=api_key, primary_model=model, timeout=120)
                ttext = _extract_output_text(td or {})
            steps_list = _steps_from_loose_text(ttext or "") or steps_list
        except Exception:
            pass

    # Never hard-fail the customer flow; return whatever we could extract.
    return {
        "steps": [s for s in (steps_list or []) if isinstance(s, str) and s.strip()][:12],
        "notes": (notes or "").strip(),
    }
