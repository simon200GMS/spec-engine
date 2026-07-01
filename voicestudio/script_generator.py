"""AI script generator for Voice Studio.

Runs generation in a background thread so the HTTP request returns immediately.
Status is written to VoiceProject.gen_status (JSONField) and polled by the browser.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from typing import Iterator

from django.conf import settings

from specs.llm import get_provider
from specs.llm.base import LLMError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

SYSTEM = """You are an expert voice script writer for children's educational electronic toys.
Your job is to generate complete, production-ready voice prompt lists optimised for Text-to-Speech (TTS) synthesis.

Output ONLY a JSON array of prompt objects. No prose, no markdown, no explanation.
Each object must have exactly these keys:
  game        - string, e.g. "Phonics Alphabet"
  category    - string sub-section, e.g. "Letters" or "Correct Response"
  prompt_key  - short snake_case identifier, unique within the project, e.g. "letter_a" or "correct_1"
  prompt_text - the exact text to be spoken aloud by the TTS voice
  order       - integer, ascending within each game (start from 1 per game)

TTS writing rules — these shape how the voice sounds:
- EXCITEMENT & ENERGY: Use exclamation marks AND ALL CAPS on the key action word for high-energy lines.
  "Let's GO!" hits harder than "Let's go!" — the ALL CAPS word gets a spoken stress boost.
  "AMAZING job!" is more exciting than "Amazing job!"
  Every game intro, correct-answer, and call-to-action line MUST have at least one ALL CAPS word.
  Examples: "Memory Game! Let's GO!", "YES! That's RIGHT!", "FANTASTIC! You got it!", "Are you READY? Here we GO!"
  Use for: game intros, correct answers, encouragement, celebrations, call-to-action phrases ("Let's go!", "Here we go!").
- SLOW & CLEAR: Use commas and ellipses to create natural pauses for instructions and letter sounds.
  "The letter... A." reads slower than "The letter A."
  Use for: letter sounds, spelling out words, instructions, "find the letter" prompts.
- EMPHASIS: Write a word in ALL CAPS to stress it. "That is CORRECT!" hits harder on the key word.
  Never write a flat "Let's go." — always "Let's GO!" or "LET'S GO!"
- WARMTH: Write conversationally, as if a friendly teacher is speaking. Contractions help — "Let's find it!" not "Let us find it."
- PACING: Break long sentences with commas. "Ready? Here we GO!" reads with a natural pause between the two thoughts.
- NUMBERS & LETTERS: Write numbers as words when spoken — "three" not "3". Spell letter sounds phonetically where needed — "The letter B says... buh."
- NO special characters except: . , ! ? ... — these all guide TTS rhythm naturally.
- NEVER use hyphens. Write "X ray" not "X-ray", "well done" not "well-done". Hyphens cause TTS to say "dash".
- Age target: 3 to 7 years old. Keep vocabulary simple, tone warm and encouraging."""


SPELLING_WORDS = """A=Ant, B=Ball, C=Cat, D=Dog, E=Egg, F=Fish, G=Goat, H=Hat, I=Igloo, J=Jam,
K=Kite, L=Lion, M=Map, N=Net, O=Owl, P=Pig, Q=Queen, R=Rat, S=Sun, T=Top,
U=Up, V=Van, W=Web, X=Box, Y=Yak, Z=Zip"""

ALPHABET_CUBE_STRUCTURE = """
This is an Alphabet Cube educational toy for ages 3-7 with 8 games:

GAME 1 — PHONICS ALPHABET
- Welcome line
- Number sounds: 0 through 9 (ten prompts)
- Letter sounds: A through Z (26 prompts) — e.g. "A says... aah", "B says... buh"

GAME 2 — PHONICS WORD
- Welcome line
- A through Z word association (26 prompts) — e.g. "A is for Apple! A, A, Apple!"

GAME 3 — STARTING LETTER GAME
- Welcome line
- 52 questions (2 per letter, A-Z) — e.g. "Can you find which letter PANDA starts with? P... P... Panda!"
- 4 CORRECT responses (varied celebration lines)
- 3 WRONG responses (gentle encouragement)

GAME 4 — FIND THE LETTER GAME
- Welcome line
- 26 questions (one per letter) — e.g. "Can you find the letter J? J, J, J!"
- 4 CORRECT responses
- 3 WRONG responses

GAME 5 — SPELLING GAME
- Welcome line
- 26 spelling questions using these words: """ + SPELLING_WORDS + """
  Each question: "Can you spell [WORD]? [letter]-[letter]-[letter]. Can you spell [WORD]?"
- 3 CORRECT responses
- 5 WRONG responses including one that spells the word out: "Let's spell it together..."

GAME 6 — THREE ENGLISH SONGS (lyrics for each)
- ABC Song
- Phonics Song
- Spelling Song

GAME 7 — MEMORY GAME
- Welcome line
- Number prompts 0-9

GAME 8 — MATCH CALCULATION
- Welcome line
- Number prompts 0-9
- Plus, Minus, Equals prompts
- Correct answer response
"""


def _user_prompt(product_idea: str, product_spec: str, game_structure: str) -> str:
    # If we have existing prompts as structure, use those; otherwise use the full spec
    structure = game_structure if len(game_structure) > 300 else ALPHABET_CUBE_STRUCTURE

    return f"""Product: {product_idea}

Game structure to implement:
{structure}

Generate the COMPLETE voice prompt list for ALL 8 games. Rules:
- Every single line must be fully written out — NO "till Z", NO "total 26", NO placeholders
- Write out all 26 letters, all 10 numbers, all 26 spelling words individually
- Apply TTS writing rules: excitement for correct answers, slow/clear for letter sounds
- prompt_key must be unique across the whole project"""


# ---------------------------------------------------------------------------
# LLM call (blocking, runs inside thread)
# ---------------------------------------------------------------------------

def _call_llm(system: str, user: str) -> str:
    provider = get_provider()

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
        except Exception as exc:
            raise LLMError(f"Anthropic API call failed: {exc}") from exc
        return "".join(chunks)

    return provider.complete(system=system, user=user, max_tokens=16000)


# ---------------------------------------------------------------------------
# Background thread workers
# ---------------------------------------------------------------------------

def _run_sa(vpk: int, user_id: int):
    """Runs in a background thread for standalone VoiceProject."""
    from django.db import connection
    from .models import VoiceProject

    try:
        vp = VoiceProject.objects.get(pk=vpk)
        idea = vp.name
        spec_summary = vp.description or idea
        game_structure = _build_game_structure_sa(vp)

        vp.gen_status = {"state": "running", "step": "Calling AI…"}
        vp.save(update_fields=["gen_status"])

        # Close DB connection before the long LLM call so the connection pool
        # is not held open during the 60-90 second Anthropic request.
        connection.close()

        raw = _call_llm(SYSTEM, _user_prompt(idea, spec_summary, game_structure))

        vp.refresh_from_db(fields=["gen_status"])
        vp.gen_status = {"state": "parsing", "step": "Parsing response…"}
        vp.save(update_fields=["gen_status"])

        prompts = _parse_prompts(raw)
        if not prompts:
            vp.gen_status = {"state": "error", "message": "AI returned an empty prompt list."}
            vp.save(update_fields=["gen_status"])
            return

        created, skipped = _save_prompts_sa(vp, prompts)
        vp.gen_status = {"state": "done", "created": created, "skipped": skipped}
        vp.save(update_fields=["gen_status"])

    except Exception as exc:
        logger.exception("Script generation failed for VoiceProject %s", vpk)
        try:
            vp = VoiceProject.objects.get(pk=vpk)
            vp.gen_status = {"state": "error", "message": str(exc)}
            vp.save(update_fields=["gen_status"])
        except Exception:
            pass


def _run_product(project_pk: int, user_id: int):
    """Runs in a background thread for Product-linked projects."""
    from specs.models import Product
    from .models import VoicePrompt

    try:
        project = Product.objects.get(pk=project_pk)
        idea = str(project.title or getattr(project, "idea", "") or "")
        spec_summary = _get_spec_summary(project)
        game_structure = _build_game_structure(project)

        raw = _call_llm(SYSTEM, _user_prompt(idea, spec_summary, game_structure))
        prompts = _parse_prompts(raw)
        if not prompts:
            return

        _save_prompts(project, prompts)

    except Exception as exc:
        logger.exception("Script generation failed for Product %s", project_pk)


# ---------------------------------------------------------------------------
# Public API — start background thread, return immediately
# ---------------------------------------------------------------------------

def start_generate_script_sa(voice_project, user) -> None:
    """Launch generation in a background thread. Updates voice_project.gen_status."""
    from .models import VoiceProject
    voice_project.gen_status = {"state": "running", "step": "Starting…"}
    voice_project.save(update_fields=["gen_status"])
    t = threading.Thread(target=_run_sa, args=(voice_project.pk, user.pk), daemon=True)
    t.start()


def start_generate_script(project, user) -> None:
    """Launch generation in a background thread for a Product."""
    t = threading.Thread(target=_run_product, args=(project.pk, user.pk), daemon=True)
    t.start()


# Legacy SSE generators kept for the generate-all flow (short enough not to timeout)
def generate_script_sa(voice_project, user) -> Iterator[dict]:
    start_generate_script_sa(voice_project, user)
    yield {"step": "Started", "done": 1, "total": 1}


def generate_script(project, user) -> Iterator[dict]:
    start_generate_script(project, user)
    yield {"step": "Started", "done": 1, "total": 1}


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
    _default = """This is a children's educational toy with buttons for letters A-Z and numbers 0-9.
Games likely include:
- Phonics: speak each letter sound
- Word association: "A is for Apple, A A Apple" through Z
- Find the letter: "Can you find the letter A?" with correct/wrong responses
- Spelling: "Can you spell CAT? c-a-t" with correct/wrong responses
- Number recognition: speak each number 0-9
- Songs: ABC song, phonics song
Generate a complete, age-appropriate (3-7 years) voice script covering all these games."""

    if project is None:
        return _default

    existing = list(
        project.voice_prompts.order_by("order", "game", "category", "prompt_key")
        .values("game", "category", "prompt_key", "prompt_text")[:200]
    )
    if not existing:
        return _default

    lines = []
    current_game = None
    for p in existing:
        if p["game"] != current_game:
            current_game = p["game"]
            lines.append(f"\nGame: {current_game}")
        lines.append(f"  [{p['category']}] {p['prompt_key']}: {p['prompt_text']}")
    return "\n".join(lines)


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

    # 3. JSON object wrapping the array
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

    # 4. Truncated — grab from first [ and recover complete objects
    if candidate is None:
        start = raw.find("[")
        if start != -1:
            candidate = raw[start:]
        else:
            preview = repr(raw[:300])
            raise ValueError(f"No JSON array found in AI response. Raw: {preview}")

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
            raise ValueError(f"Could not recover objects from truncated response. Raw: {preview}")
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


def _save_prompts_sa(voice_project, prompts: list[dict]) -> tuple[int, int]:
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


def _save_prompts(project, prompts: list[dict]) -> tuple[int, int]:
    from .models import VoicePrompt
    created = skipped = 0
    existing_keys = set(project.voice_prompts.values_list("prompt_key", flat=True))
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
