"""`resume_reader` (Folio): a resume becomes a list of facts, each copied word for word.

It is never given the job's requirements, so it cannot read with an answer in mind. A line it
returns that is not in the resume is dropped, so nothing can be made up. Works with AI off.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from relay.core.engine.ports import SkillOutput
from relay.core.engine.sealed import seal_value
from relay.core.errors import LowConfidence
from relay.models.types import ChatMessage, ModelClient, ModelRequest, ModelUnavailable
from relay.skills.base import SkillManifest, load_manifest, load_prompt

MAX_FACTS = 60
_HEADING = re.compile(
    r"^(?:(?:work|professional|technical|key|other|personal) )?(?:resume|curriculum vitae|cv|profile|summary|"
    r"objective|experience|employment|history|work history|education|qualifications|skills|languages|"
    r"projects|certifications|achievements|awards|interests|hobbies|references|details|declaration)\s*:?$",
    re.I,
)


def _plain(text: str) -> str:
    return " ".join(text.casefold().split())


def lines_as_facts(resume: str) -> list[str]:
    """Every line that says something, without headings. The result when no model is available."""
    lines = [line.strip(" \u2022*-\u2013\t") for line in resume.splitlines()]
    return [line for line in lines if len(line) > 3 and not _HEADING.match(line)][:MAX_FACTS]


def only_quotes(facts: list[Any], resume: str) -> list[str]:
    """The facts that really are in the resume, once each."""
    source = _plain(resume)
    quotes = [str(f).strip() for f in facts if len(str(f).strip()) > 3]
    return list(dict.fromkeys(q for q in quotes if _plain(q) in source))[:MAX_FACTS]


class ResumeReaderSkill:
    """Implements `SkillPort`."""

    name = "resume_reader"

    def __init__(self, router: ModelClient, manifest: SkillManifest | None = None) -> None:
        """Bind the router. The manifest defaults to `definitions/skills/resume_reader.yaml`."""
        self.manifest = manifest or load_manifest(self.name)
        self.allowed_actions = list(self.manifest.allowed_actions)
        self._router = router
        self._prompt = load_prompt(self.manifest)

    def run(self, inputs: Mapping[str, Any], *, run_id: Any, step_run_id: Any) -> SkillOutput:
        """Return `{facts, count}` for `inputs["resume"]`; `facts` is sealed."""
        resume = str(inputs["resume"])
        facts = lines_as_facts(resume)
        model_id = prompt_version = None
        try:
            result = self._router.complete(
                ModelRequest(
                    skill=self.name,
                    skill_version=str(self.manifest.version),
                    prompt_version=self.manifest.prompt_version,
                    messages=[
                        ChatMessage(role="system", content=self._prompt),
                        ChatMessage(role="user", content=resume),
                    ],
                    output_schema=self.manifest.output_schema,
                    run_id=run_id,
                    step_run_id=step_run_id,
                    max_output_tokens=self.manifest.max_output_tokens,
                )
            )
        except (LowConfidence, ModelUnavailable):
            result = None
        if result is not None:
            model_id, prompt_version = result.model_id, result.prompt_version
            if not self._router.is_offline(result.tier):
                facts = only_quotes(list(result.output.get("facts") or []), resume) or facts
        return SkillOutput(
            output={"facts": seal_value(facts), "count": len(facts)},
            skill_version=str(self.manifest.version),
            prompt_version=prompt_version,
            model_id=model_id,
        )
