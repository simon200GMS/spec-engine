"""AI script generator for Voice Studio.

Calls the configured LLM provider to generate a complete voice prompt list
for a product, then bulk-creates VoicePrompt records. Yields SSE-compatible
progress dicts so callers can stream updates to the browser.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Iterator

from django.conf import settings

from specs.llm import get_provider
from specs.llm.base import LLMError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

SYSTEM = """You are an expert content writer for children's educational electronic toys.
Your job is to generate complete, production-ready voice script lists for toy manufacturers.

Output ONLY a JSON array of prompt objects. No prose, no markdown, no explanation.
Each object must have exactly these keys:
  game        - string, e.g. "Phonics Alphabet"
  category    - string sub-section, e.g. "Letters" or "Correct Response"
  prompt_key  - short snake_case identifier, unique within the project, e.g. "letter_a" or "correct_1"
  prompt_text - the exact text to be spoken aloud by the TTS voice
  order       - integer, ascending within each game (start from 1 per game)

Rules:
- prompt_text must be natural spoken English, no special characters
- Keep children's vocabulary — simple, clear, encouraging
- Numbers should be written as words where spoken (e.g. "one" not "1") EXCEPT in the prompt_key
- Make prompt_text sound warm and friendly for ages 3-7"""


def _user_prompt(product_idea: str, product_spec: str, game_structure: str) -> str:
    return f"""Product: {product_idea}

Spec summary: {product_spec}

Game structure from supplier (fill in all the missing content):
{game_structure}

Generate the COMPLETE voice prompt list. Include every single line that needs to be recorded —
no placeholders, no "till Z" shorthands. Every line must be fully written out."""


# ---------------------------------------------------------------------------
# Streaming LLM call — keeps SSE connection alive during long generation
# ---------------------------------------------------------------------------

def _stream_complete(system: str, user: str) -> Iterator[dict]:
    """Stream the LLM response, yielding ping events while waiting and returning
    the full text as the last yielded dict: {"raw": "..."}."""
    provider = get_provider()

    # If Anthropic: use native streaming so we can forward tokens / heartbeats
    if getattr(provider, "name", "") == "anthropic" and settings.ANTHROPIC_API_KEY:
        try:
            import anthropic
        except ImportError:
            raise LLMError("The 'anthropic' package is not installed.")

        client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        chunks = []
        try:
            with client.messages.stream(
                model=settings.ANTHROPIC_MODEL,
                max_tokens=16000,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
            ) as stream:
                for text in stream.text_stream:
                    chunks.append(text)
                    # Yield a ping every ~50 chunks to keep the SSE connection alive
                    if len(chunks) % 10 == 0:
                        yield {"ping": True, "tokens": len(chunks)}
        except Exception as exc:
            raise LLMError(f"Anthropic API call failed: {exc}") from exc

        yield {"raw": "".join(chunks)}
        return

    # Fallback: blocking complete() for non-Anthropic providers
    raw = provider.complete(system=system, user=user, max_tokens=16000)
    yield {"raw": raw}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_script_sa(voice_project, user) -> Iterator[dict]:
    """Standalone version — VoiceProject instead of Product."""
    yield {"step": "Preparing context…", "done": 0, "total": 4}

    idea = str(voice_project.name)
    spec_summary = voice_project.description or idea

    yield {"step": "Building game structure…", "done": 1, "total": 4}
    game_structure = _build_game_structure_sa(voice_project)

    yield {"step": "Calling AI to generate script…", "done": 2, "total": 4}
    try:
        raw = None
        for event in _stream_complete(SYSTEM, _user_prompt(idea, spec_summary, game_structure)):
            if "ping" in event:
                yield event  # forward heartbeat to browser
            elif "raw" in event:
                raw = event["raw"]
    except LLMError as exc:
        yield {"error": str(exc)}
        return
    except Exception as exc:
        yield {"error": f"LLM call failed: {exc}"}
        return

    yield {"step": "Parsing and saving prompts…", "done": 3, "total": 4}
    try:
        prompts = _parse_prompts(raw or "")
    except Exception as exc:
        yield {"error": f"Could not parse LLM response: {exc}"}
        return

    if not prompts:
        yield {"error": "AI returned an empty prompt list. Try again."}
        return

    created, skipped = _save_prompts_sa(voice_project, prompts, user)
    yield {"step": "Done", "done": 4, "total": 4, "created": created, "skipped": skipped}


def generate_script(project, user) -> Iterator[dict]:
    """Generate complete voice prompts for *project* and save them."""
    yield {"step": "Preparing product context…", "done": 0, "total": 4}

    idea = str(project.title or project.idea or "")
    spec_summary = _get_spec_summary(project)

    yield {"step": "Building game structure…", "done": 1, "total": 4}
    game_structure = _build_game_structure(project)

    yield {"step": "Calling AI to generate script…", "done": 2, "total": 4}
    try:
        raw = None
        for event in _stream_complete(SYSTEM, _user_prompt(idea, spec_summary, game_structure)):
            if "ping" in event:
                yield event
            elif "raw" in event:
                raw = event["raw"]
    except LLMError as exc:
        yield {"error": str(exc)}
        return
    except Exception as exc:
        yield {"error": f"LLM call failed: {exc}"}
        return

    yield {"step": "Parsing and saving prompts…", "done": 3, "total": 4}
    try:
        prompts = _parse_prompts(raw or "")
    except Exception as exc:
        yield {"error": f"Could not parse LLM response: {exc}"}
        return

    if not prompts:
        yield {"error": "AI returned an empty prompt list. Try again."}
        return

    created, skipped = _save_prompts(project, prompts, user)
    yield {"step": "Done", "done": 4, "total": 4, "created": created, "skipped": skipped}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_spec_summary(project) -> str:
    try:
        spec = project.specification
        sections = spec.sections or {}
        parts = []
        for key in ("product_overview", "software", "features", "target_users"):
            val = sections.get(key)
            if val:
                parts.append(str(val)[:300])
        return " | ".join(parts) or str(project.idea or "")[:500]
    except Exception:
        return str(getattr(project, "idea", "") or "")[:500]


def _build_game_structure(project) -> str:
    """Use existing VoicePrompts as the structure skeleton, or a generic template."""
    if project is None:
        return """This is a children's educational toy with buttons for letters A-Z and numbers 0-9.
Games likely include:
- Phonics: speak each letter sound
- Word association: "A is for Apple, A A Apple" through Z
- Find the letter: "Can you find the letter A?" with correct/wrong responses
- Spelling: "Can you spell CAT? c-a-t" with correct/wrong responses
- Number recognition: speak each number 0-9
- Songs: ABC song, phonics song
Generate a complete, age-appropriate (3-7 years) voice script covering all these games."""

    existing = list(
        project.voice_prompts.order_by("order", "game", "category", "prompt_key")
        .values("game", "category", "prompt_key", "prompt_text")[:200]
    )

    if existing:
        lines = []
        current_game = None
        for p in existing:
            if p["game"] != current_game:
                current_game = p["game"]
                lines.append(f"\nGame: {current_game}")
            lines.append(f"  [{p['category']}] {p['prompt_key']}: {p['prompt_text']}")
        return "\n".join(lines)

    return """This is a children's educational toy with buttons for letters A-Z and numbers 0-9.
Games likely include:
- Phonics: speak each letter sound
- Word association: "A is for Apple, A A Apple" through Z
- Find the letter: "Can you find the letter A?" with correct/wrong responses
- Spelling: "Can you spell CAT? c-a-t" with correct/wrong responses
- Number recognition: speak each number 0-9
- Songs: ABC song, phonics song
Generate a complete, age-appropriate (3-7 years) voice script covering all these games."""


def _parse_prompts(raw: str) -> list[dict]:
    # 1. Fenced ```json [...] ``` block
    fenced = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", raw, re.DOTALL)
    candidate = fenced.group(1) if fenced else None

    # 2. Bare [...] array anywhere in the text
    if candidate is None:
        start = raw.find("[")
        end = raw.rfind("]")
        if start != -1 and end != -1 and end > start:
            candidate = raw[start: end + 1]

    # 3. JSON object wrapping the array — e.g. {"prompts": [...]}
    if candidate is None:
        obj_start = raw.find("{")
        obj_end = raw.rfind("}")
        if obj_start != -1 and obj_end != -1 and obj_end > obj_start:
            try:
                obj = json.loads(raw[obj_start: obj_end + 1])
                if isinstance(obj, dict):
                    for v in obj.values():
                        if isinstance(v, list):
                            return _validate_prompts(v)
            except (json.JSONDecodeError, ValueError):
                pass

    # 4. Truncated response — grab from first [ to end and recover complete objects
    if candidate is None:
        start = raw.find("[")
        if start != -1:
            candidate = raw[start:]
        else:
            preview = repr(raw[:300])
            raise ValueError(f"No JSON array found in AI response. Raw (first 300 chars): {preview}")

    # Try strict parse; fall back to recovering complete objects from truncated JSON
    try:
        data = json.loads(candidate)
        if not isinstance(data, list):
            raise ValueError("Expected a JSON array")
        return _validate_prompts(data)
    except json.JSONDecodeError:
        objects = re.findall(r'\{[^{}]*\}', candidate, re.DOTALL)
        recovered = []
        for obj_str in objects:
            try:
                recovered.append(json.loads(obj_str))
            except json.JSONDecodeError:
                continue
        if not recovered:
            preview = repr(raw[:300])
            raise ValueError(f"Could not recover any objects from truncated response. Raw: {preview}")
        return _validate_prompts(recovered)


def _validate_prompts(data: list) -> list[dict]:
    required = {"game", "category", "prompt_key", "prompt_text", "order"}
    result = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if not required.issubset(item.keys()):
            continue
        result.append({
            "game":        str(item["game"]).strip()[:100],
            "category":    str(item["category"]).strip()[:100],
            "prompt_key":  str(item["prompt_key"]).strip()[:100],
            "prompt_text": str(item["prompt_text"]).strip(),
            "order":       int(item["order"]),
        })
    return result


def _build_game_structure_sa(voice_project) -> str:
    existing = list(
        voice_project.prompts.order_by("order", "game", "category", "prompt_key")
        .values("game", "category", "prompt_key", "prompt_text")[:200]
    )
    if existing:
        lines = []
        current_game = None
        for p in existing:
            if p["game"] != current_game:
                current_game = p["game"]
                lines.append(f"\nGame: {current_game}")
            lines.append(f"  [{p['category']}] {p['prompt_key']}: {p['prompt_text']}")
        return "\n".join(lines)
    desc = voice_project.description or ""
    return desc or _build_game_structure(None)


def _save_prompts_sa(voice_project, prompts: list[dict], user) -> tuple[int, int]:
    from .models import VoicePrompt
    created = skipped = 0
    existing_keys = set(voice_project.prompts.values_list("prompt_key", flat=True))
    to_create = []
    for p in prompts:
        key = p["prompt_key"]
        if key in existing_keys:
            skipped += 1
            continue
        existing_keys.add(key)
        to_create.append(VoicePrompt(
            voice_project=voice_project,
            game=p["game"],
            category=p["category"],
            prompt_key=key,
            prompt_text=p["prompt_text"],
            order=p["order"],
        ))
    if to_create:
        VoicePrompt.objects.bulk_create(to_create, batch_size=200)
        created = len(to_create)
    return created, skipped


def _save_prompts(project, prompts: list[dict], user) -> tuple[int, int]:
    from .models import VoicePrompt

    created = skipped = 0
    existing_keys = set(
        project.voice_prompts.values_list("prompt_key", flat=True)
    )

    to_create = []
    for p in prompts:
        key = p["prompt_key"]
        if key in existing_keys:
            skipped += 1
            continue
        existing_keys.add(key)
        to_create.append(VoicePrompt(
            project=project,
            game=p["game"],
            category=p["category"],
            prompt_key=key,
            prompt_text=p["prompt_text"],
            order=p["order"],
        ))

    if to_create:
        VoicePrompt.objects.bulk_create(to_create, batch_size=200)
        created = len(to_create)

    return created, skipped
