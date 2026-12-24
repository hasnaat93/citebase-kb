"""Shared data contracts. Pure pydantic, runtime-safe (no mcp, anthropic, pypdf, docx, reportlab).

Layout and owners of additive changes (add fields with defaults or new classes; never rename
or remove a field; say so in your final report):
  docs.py     ControlBlock, DocRecord, Chunk                        (ingest)
  index.py    Flags, Relations, FloorParams, RoleIndexMeta           (ingest, retrieval)
  search.py   Principal, SearchHit, Explanation, SearchResponse      (retrieval)
  answer.py   AnswerDoc, CheckedAnswer, QuoteMatch                   (answer checker)
  tools.py    Input and output models of the five tools              (agent tools; MCP and API reuse)
  agent.py    DriverStep, Turn, Trace, ReplayResult                  (agent loop, drivers, replay)
  evals.py    Question, Fact, EvalEnvelope and per-eval payloads     (evals)
"""

from citebase.models.agent import *  # noqa: F403
from citebase.models.answer import *  # noqa: F403
from citebase.models.docs import *  # noqa: F403
from citebase.models.evals import *  # noqa: F403
from citebase.models.index import *  # noqa: F403
from citebase.models.search import *  # noqa: F403
from citebase.models.tools import *  # noqa: F403
