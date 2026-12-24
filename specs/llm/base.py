"""Base provider interface and shared JSON-completion plumbing.

A real provider only needs to implement :meth:`LLMProvider.complete` (a single
system+user -> text call). The two domain methods used by the service layer —
:meth:`generate_questions` and :meth:`generate_specification` — are implemented
once here in terms of ``complete`` and tolerant JSON parsing, so every text
model behaves identically. The mock provider overrides the domain methods
directly because it has no underlying model to call.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod

from .. import prompts


class LLMError(RuntimeError):
    """Raised when a provider fails or returns unusable output."""


# Output-token budget for full specification generation. A safety-rich 11-section
# spec plus 8-16 features, 8-20 BOM lines and cost lines routinely exceeds 8k
# output tokens; when the response hit the old 8000 cap it was cut off inside the
# trailing arrays and the JSON repair silently returned a spec with no features
# and no BOM. Claude Sonnet 4.6 supports far larger outputs.
SPEC_MAX_TOKENS = 16000


class LLMProvider(ABC):
    name: str = "base"

    @property
    def model_name(self) -> str:
        return ""

    @abstractmethod
    def complete(self, *, system: str, user: str, max_tokens: int = 4096) -> str:
        """Return the model's text completion for the given system+user prompt."""
        raise NotImplementedError

    # --- Domain methods (shared) ------------------------------------------
    def answer(self, *, system: str, user: str, max_tokens: int = 1500) -> str:
        """Free-text completion (used by the engineering assistant).

        Real providers inherit this (delegates to ``complete``). The mock
        provider overrides it to return a useful offline response.
        """
        return self.complete(system=system, user=user, max_tokens=max_tokens)

    def generate_questions(self, idea: str, safety_block: str = "") -> list[dict]:
        raw = self.complete(
            system=prompts.INTAKE_SYSTEM,
            user=prompts.intake_user_prompt(idea, safety_block=safety_block),
            max_tokens=1500,
        )
        data = _extract_json(raw)
        questions = data.get("questions", []) if isinstance(data, dict) else []
        cleaned = []
        for q in questions:
            text = (q.get("question") or "").strip()
            if text:
                cleaned.append(
                    {"question": text, "helptext": (q.get("helptext") or "").strip()}
                )
        return cleaned

    def generate_specification(
        self,
        idea: str,
        qa_pairs: list[tuple[str, str]],
        volume: int,
        safety_block: str = "",
    ) -> dict:
        self.last_stop_reason = ""
        raw = self.complete(
            system=prompts.SPEC_SYSTEM,
            user=prompts.spec_user_prompt(idea, qa_pairs, volume, safety_block=safety_block),
            max_tokens=SPEC_MAX_TOKENS,
        )
        data = _extract_json(raw)
        if not isinstance(data, dict) or "sections" not in data:
            raise LLMError("Provider did not return a valid specification payload.")
        if getattr(self, "last_stop_reason", "") == "max_tokens":
            data["_truncated"] = True
        return data

    def generate_features_and_bom(
        self,
        idea: str,
        spec_summary: str,
        volume: int,
        need_features: bool = True,
        need_bom: bool = True,
    ) -> dict:
        """Follow-up call that returns ONLY the features / BOM / cost lines JSON.

        Used when a full specification response came back without these arrays
        (e.g. truncated at the output-token limit, or the model used a different
        key). Returns a dict (possibly empty on failure is NOT swallowed here).
        """
        raw = self.complete(
            system=prompts.FEATURES_BOM_SYSTEM,
            user=prompts.features_bom_user_prompt(
                idea, spec_summary, volume, need_features=need_features, need_bom=need_bom
            ),
            max_tokens=SPEC_MAX_TOKENS,
        )
        data = _extract_json(raw)
        return data if isinstance(data, dict) else {}

    def generate_pcb_schematic(
        self,
        mcu_name: str,
        mcu_family: str,
        components_list: str,
        bom_summary: str,
        hw_spec: str,
        firmware_pins: str,
    ) -> dict:
        """Generate PCB pin assignments, design checklist, and KiCad netlist.

        Two-call strategy: first get structured JSON (fast), then generate
        the KiCad netlist from the parsed pin data (separate call, shorter).
        Returns a dict with keys: pin_assignments, power_nets, checklist,
        passive_components, kicad_netlist, schematic_notes.
        """
        # Call 1: structured schematic data (JSON only, no netlist)
        raw = self.complete(
            system=prompts.PCB_SYSTEM,
            user=prompts.pcb_user_prompt(
                mcu_name=mcu_name,
                mcu_family=mcu_family,
                components_list=components_list,
                bom_summary=bom_summary,
                hw_spec=hw_spec,
                firmware_pins=firmware_pins,
            ),
            max_tokens=4096,
        )
        data = _extract_json(raw)
        if not isinstance(data, dict) or "pin_assignments" not in data:
            raise LLMError("PCB provider did not return a valid schematic payload.")

        # Call 2: KiCad netlist from the parsed pin assignments
        try:
            netlist_raw = self.complete(
                system=prompts.KICAD_SYSTEM,
                user=prompts.kicad_user_prompt(
                    mcu_name=mcu_name,
                    pin_assignments=data.get("pin_assignments", []),
                    passive_components=data.get("passive_components", []),
                ),
                max_tokens=2500,
            )
            data["kicad_netlist"] = netlist_raw.strip()
        except Exception:
            data["kicad_netlist"] = ""
        return data

    def generate_product_architectures(
        self,
        product_idea: str,
        components_data: str,
    ) -> dict:
        """Detect product category and generate architecture options (Step 0)."""
        from .. import prompts as p
        user = p.product_architecture_user_prompt(
            product_idea=product_idea,
            components_data=components_data,
        )
        raw = self.complete(system=p.PRODUCT_ARCHITECTURE_SYSTEM, user=user, max_tokens=4000)
        result = _extract_json(raw)
        if not isinstance(result, dict) or "architectures" not in result:
            raise LLMError("Architecture provider did not return a valid payload.")
        return result

    def generate_internal_layout(
        self,
        product_idea: str,
        components_data: str,
        architecture_summary: str = "",
    ) -> dict:
        """Generate a component-level internal layout plan (Design V2 Step 1)."""
        from .. import prompts as p
        user = p.internal_layout_user_prompt(
            product_idea=product_idea,
            components_data=components_data,
            architecture_summary=architecture_summary,
        )
        raw = self.complete(system=p.INTERNAL_LAYOUT_SYSTEM, user=user, max_tokens=2000)
        result = _extract_json(raw)
        if not isinstance(result, dict):
            raise LLMError("Internal layout provider did not return a valid JSON object.")
        return result

    def generate_design_concepts(
        self,
        product_idea: str,
        spec_summary: str,
        components_data: str,
        cost_target: str,
        manufacturing_method: str,
        safety_requirements: str,
        layout_summary: str = "",
        architecture_summary: str = "",
    ) -> list[dict]:
        """Generate 2–3 product design concepts grounded in real component data.

        Returns a list of concept dicts matching the DESIGN_CONCEPT_SYSTEM schema.
        """
        from .. import prompts as p
        user = p.design_concept_user_prompt(
            product_idea=product_idea,
            spec_summary=spec_summary,
            components_data=components_data,
            cost_target=cost_target,
            manufacturing_method=manufacturing_method,
            safety_requirements=safety_requirements,
            layout_summary=layout_summary,
            architecture_summary=architecture_summary,
        )
        raw = self.complete(system=p.DESIGN_CONCEPT_SYSTEM, user=user, max_tokens=6000)
        result = _extract_json_array(raw)
        if not isinstance(result, list) or not result:
            raise LLMError("Design concept provider did not return a valid concept array.")
        return result

    def generate_enclosure(self, product_idea: str, product_spec: str, components_list: str) -> dict:
        from specs.prompts import ENCLOSURE_SYSTEM, enclosure_user_prompt
        user = enclosure_user_prompt(product_idea, product_spec, components_list)
        text = self.complete(system=ENCLOSURE_SYSTEM, user=user, max_tokens=1500)
        return _extract_json(text)

    def generate_firmware(
        self,
        mcu_name: str,
        mcu_family: str,
        hw_spec: str,
        sw_spec: str,
        features: str,
        bom_summary: str,
    ) -> str:
        """Generate firmware source code for the selected MCU.

        Returns a multi-file firmware bundle as a single annotated text:
        each file is delimited by '// === FILE: <path> ===' headers so it can
        be split and saved individually by the caller.
        """
        system = prompts.FIRMWARE_SYSTEM
        user = prompts.firmware_user_prompt(
            mcu_name=mcu_name,
            mcu_family=mcu_family,
            hw_spec=hw_spec,
            sw_spec=sw_spec,
            features=features,
            bom_summary=bom_summary,
        )
        return self.complete(system=system, user=user, max_tokens=6000)


def _extract_json_array(text: str) -> list:
    """Best-effort parse of a JSON array from a model response."""
    if not text:
        raise LLMError("Empty response from LLM provider.")

    # Try fenced ```json [...] ``` first
    fenced = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None

    if candidate is None:
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end != -1 and end > start:
            candidate = text[start: end + 1]
        elif start != -1:
            candidate = text[start:]

    if candidate is None:
        raise LLMError("No JSON array found in LLM response.")

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        repaired = _repair_json(candidate)
        try:
            return json.loads(repaired)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Could not parse JSON array from LLM response: {exc}") from exc


def _extract_json(text: str) -> dict:
    """Best-effort parse of a JSON object from a model response.

    Handles fenced ```json blocks, leading/trailing prose, and truncated
    responses by attempting to repair unclosed braces/brackets.
    """
    if not text:
        raise LLMError("Empty response from LLM provider.")

    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None

    if candidate is None:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = text[start : end + 1]
        elif start != -1:
            # Truncated response — take from opening brace to end of text
            candidate = text[start:]

    if candidate is None:
        raise LLMError("No JSON object found in LLM response.")

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        # Try to repair truncated JSON by closing open structures
        repaired = _repair_json(candidate)
        try:
            return json.loads(repaired)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Could not parse JSON from LLM response: {exc}") from exc


def _repair_json(text: str) -> str:
    """Close any unclosed brackets/braces in a truncated JSON string."""
    # Strip trailing incomplete tokens (partial string, partial number)
    text = text.rstrip()
    # Remove trailing comma before we close
    text = re.sub(r",\s*$", "", text)
    # Count unclosed structures
    stack = []
    in_string = False
    escape_next = False
    for ch in text:
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if stack and stack[-1] == ch:
                stack.pop()
    # If we're inside an unclosed string, close it
    if in_string:
        text += '"'
    # Close all open structures in reverse
    text += "".join(reversed(stack))
    return text
