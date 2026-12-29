"""LLM call / token counters and retrieve-cache event logs.

Writes JSONL under `reverie/backend_server/logs/` (gitignored):

  - llm_usage.jsonl       one record per chat completion
  - retrieve_cache.jsonl  one record per focal-point retrieve

Token counts are taken only from the API response `usage` field
(prompt/input, completion/output, total). If usage is missing, token
fields are left null and the call is still counted. Secrets are never
written.
"""
from __future__ import annotations

import datetime
import json
import os
import threading

_LOG_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "logs")
)
LLM_LOG_PATH = os.path.join(_LOG_DIR, "llm_usage.jsonl")
RETRIEVE_LOG_PATH = os.path.join(_LOG_DIR, "retrieve_cache.jsonl")

_lock = threading.Lock()
_call_count = 0
_sum_prompt = 0
_sum_completion = 0
_sum_total = 0


def reset_counters():
  global _call_count, _sum_prompt, _sum_completion, _sum_total
  with _lock:
    _call_count = 0
    _sum_prompt = 0
    _sum_completion = 0
    _sum_total = 0


def get_counters():
  with _lock:
    return {
        "call_count": _call_count,
        "prompt_tokens": _sum_prompt,
        "completion_tokens": _sum_completion,
        "total_tokens": _sum_total,
    }


def _get_field(obj, *names):
  if obj is None:
    return None
  for name in names:
    if isinstance(obj, dict) and name in obj:
      return obj[name]
    if hasattr(obj, name):
      return getattr(obj, name)
  return None


def extract_usage(completion):
  """Return (prompt, completion, total) tokens, or Nones if usage is absent."""
  usage = _get_field(completion, "usage")
  if not usage:
    return None, None, None
  prompt = _get_field(usage, "prompt_tokens", "input_tokens")
  completion_toks = _get_field(usage, "completion_tokens", "output_tokens")
  total = _get_field(usage, "total_tokens")
  def _to_int(val):
    if val is None or val == "":
      return None
    try:
      return int(val)
    except (TypeError, ValueError):
      return None
  prompt = _to_int(prompt)
  completion_toks = _to_int(completion_toks)
  total = _to_int(total)
  if total is None and prompt is not None and completion_toks is not None:
    total = prompt + completion_toks
  return prompt, completion_toks, total


def _write_jsonl(path, record):
  try:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, default=str)
    with open(path, "a") as outfile:
      outfile.write(line + "\n")
  except Exception as exc:
    print("[token_counter] failed to write log: %s" % exc)


def log_llm_completion(completion, model=None, source="chat"):
  """Record one LLM call. Safe to call even when usage is missing."""
  global _call_count, _sum_prompt, _sum_completion, _sum_total
  prompt, completion_toks, total = extract_usage(completion)
  if model is None:
    model = _get_field(completion, "model")
  with _lock:
    _call_count += 1
    call_index = _call_count
    if prompt is not None:
      _sum_prompt += prompt
    if completion_toks is not None:
      _sum_completion += completion_toks
    if total is not None:
      _sum_total += total
    snapshot = {
        "call_index": call_index,
        "cumulative_calls": _call_count,
        "cumulative_prompt_tokens": _sum_prompt,
        "cumulative_completion_tokens": _sum_completion,
        "cumulative_total_tokens": _sum_total,
    }
  record = {
      "time": datetime.datetime.now().isoformat(timespec="seconds"),
      "event": "llm_call",
      "source": source,
      "model": model,
      "prompt_tokens": prompt,
      "completion_tokens": completion_toks,
      "total_tokens": total,
  }
  record.update(snapshot)
  _write_jsonl(LLM_LOG_PATH, record)
  return record


def log_retrieve_event(persona_name, hit, similarity, threshold, latency_ms,
                       n_count, reason, focal_preview=None, sim_time=None,
                       cache_enabled=True):
  record = {
      "time": datetime.datetime.now().isoformat(timespec="seconds"),
      "event": "retrieve",
      "persona": persona_name,
      "sim_time": sim_time,
      "hit": bool(hit),
      "cache_enabled": bool(cache_enabled),
      "similarity": None if similarity is None else float(similarity),
      "threshold": None if threshold is None else float(threshold),
      "latency_ms": None if latency_ms is None else round(float(latency_ms), 3),
      "n_count": n_count,
      "reason": reason,
      "focal_preview": focal_preview,
  }
  _write_jsonl(RETRIEVE_LOG_PATH, record)
  return record
