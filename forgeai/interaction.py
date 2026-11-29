"""How the factory talks to the requester: CLI dialogue, unattended (auto), or the web UI."""
from __future__ import annotations

import json
import threading
from typing import Any, Callable


class Interaction:
    mode = "base"

    def ask(self, questions: list[dict[str, str]]) -> list[dict[str, str]]:
        """Return [{question, answer, source}] where source is 'requester' or 'assumption'."""
        raise NotImplementedError

    def approve(self, requirements: dict[str, Any]) -> tuple[dict[str, Any], str]:
        """Human checkpoint. Returns (possibly edited requirements, decision)."""
        raise NotImplementedError


class AutoInteraction(Interaction):
    """Unattended runs: the interviewer's stated default assumption becomes the answer, and is labelled as such."""

    mode = "auto"

    def ask(self, questions):
        return [{"question": q["question"], "answer": q.get("default_assumption", ""), "source": "assumption"} for q in questions]

    def approve(self, requirements):
        return requirements, "auto-approved (unattended run; no human checkpoint)"


class CLIInteraction(Interaction):
    mode = "cli"

    def __init__(self, out: Callable[[str], None] = print, inp: Callable[[str], str] = input):
        self.out, self.inp = out, inp

    def ask(self, questions):
        answers = []
        if questions:
            self.out("\nForgeAI has a few questions (press Enter to accept the suggested assumption):\n")
        for i, q in enumerate(questions, 1):
            self.out(f"  Q{i}. {q['question']}")
            self.out(f"      default: {q.get('default_assumption','')}")
            a = self.inp("      > ").strip()
            answers.append({"question": q["question"], "answer": a or q.get("default_assumption", ""), "source": "requester" if a else "assumption"})
        return answers

    def approve(self, requirements):
        self.out("\nRequirements draft:\n" + json.dumps(requirements, indent=2, ensure_ascii=False))
        while True:
            d = self.inp("\nApprove? [y]es / [e]dit a field / [n]o, abort: ").strip().lower() or "y"
            if d.startswith("y"):
                return requirements, "approved by requester"
            if d.startswith("n"):
                raise SystemExit("Requester rejected the requirements; nothing was generated.")
            field = self.inp("  field name: ").strip()
            if field not in requirements:
                self.out("  unknown field")
                continue
            cur = requirements[field]
            raw = self.inp(f"  new value ({'JSON list' if isinstance(cur, list) else 'text'}): ").strip()
            try:
                requirements[field] = json.loads(raw) if isinstance(cur, list) else raw
            except json.JSONDecodeError:
                self.out("  could not parse that as a JSON list")


class WebInteraction(Interaction):
    """Blocks the factory thread until the browser answers. Used by forgeai.server."""

    mode = "web"

    def __init__(self, timeout_s: float = 1800):
        self.timeout_s = timeout_s
        self.pending: dict[str, Any] | None = None
        self._event = threading.Event()
        self._reply: Any = None

    def _wait(self, kind: str, payload: Any) -> Any:
        self._reply = None
        self._event.clear()
        self.pending = {"kind": kind, "payload": payload}
        got = self._event.wait(self.timeout_s)
        self.pending = None
        return self._reply if got else None

    def respond(self, reply: Any) -> None:
        self._reply = reply
        self._event.set()

    def ask(self, questions):
        reply = self._wait("questions", questions) or {}
        out = []
        for i, q in enumerate(questions):
            a = str(reply.get(str(i), "")).strip()
            out.append({"question": q["question"], "answer": a or q.get("default_assumption", ""), "source": "requester" if a else "assumption"})
        return out

    def approve(self, requirements):
        reply = self._wait("approve", requirements)
        if reply is None:
            return requirements, "auto-approved (no response before timeout)"
        if reply.get("decision") == "reject":
            raise RuntimeError("Requester rejected the requirements; nothing was generated.")
        edited = reply.get("requirements") or requirements
        changed = edited != requirements
        return edited, "approved with edits by requester" if changed else "approved by requester"
