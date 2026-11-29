"""Quick check of intake -> guard -> tool selection on a demo (no evals). Usage: python scripts/smoke_stage1.py hr"""
import json
import sys
import time

from forgeai.config import Settings
from forgeai.docs import load_folder
from forgeai.generator import select_tools
from forgeai.guard import check_groundability
from forgeai.intake import run_intake
from forgeai.interaction import AutoInteraction
from forgeai.llm import LLM

demo = sys.argv[1] if len(sys.argv) > 1 else "hr"
t = time.time()
llm = LLM(Settings())
docs = load_folder(f"demos/{demo}/docs")
brief = open(f"demos/{demo}/brief.md", encoding="utf-8").read()
req = run_intake(llm, brief, docs, AutoInteraction())
print(json.dumps({k: req[k] for k in ("agent_name", "scope", "requested_capabilities", "must_answer_topics", "must_refuse_topics")}, indent=1))
print("Q&A:", json.dumps(req["clarifications"], indent=1))
req = check_groundability(llm, req, docs)
tools, dec = select_tools(llm, req, docs)
print("tools:", [t["name"] for t in tools])
print("flags:", json.dumps(req["groundability"]["flags"], indent=1))
print(f"{time.time()-t:.0f}s", llm.usage.snapshot()["total_tokens"], "tokens")
