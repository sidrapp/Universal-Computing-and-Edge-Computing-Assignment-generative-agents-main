"""Semantic retrieval cache for official Generative Agents `new_retrieve`.

This module sits only at the retrieve entry. It does not change prompts,
planning, reflection, action, or the official recency/relevance/importance
scoring used on a cache miss.

Cache layout (per persona, never shared across agents)
-----------------------------------------------------
Each entry stores:
  - the cached query embedding (same MiniLM path as official retrieve)
  - the memory node IDs returned by official `new_retrieve`, in score order
  - the `n_count` used when the entry was written
  - a memory-stream fingerprint and a wall-clock timestamp

Lookup
------
Embed the new focal point, compute cosine similarity against that agent's
cached query vectors, and on max similarity >= threshold (default 0.90)
return the resolved node list without running weighted scoring. On a miss,
call official `new_retrieve` and write the result back.

Invalidation (stale-cache safety)
---------------------------------
An entry is dropped and treated as a miss when any of the following hold:

1. Unresolvable IDs: any cached memory ID is missing from
   `persona.a_mem.id_to_node`. The cache never returns a partial or
   dangling list.
2. Stream mutation: the fingerprint of non-idle memories
   (`seq_event` + `seq_thought`, same idle filter as official retrieve)
   no longer matches. Growth, deletion, or replacement of scored
   memories all invalidate the entry, so newly added memories cannot be
   skipped.
3. TTL: the entry is older than `retrieval_cache_ttl_sec` (default 3600
   wall-clock seconds).
4. LRU: each persona keeps at most `retrieval_cache_max_size` entries
   (default 128); the least recently used entry is evicted.

Recency (`last_accessed`) changes alone do not invalidate an entry.
That is an accepted tradeoff: similar queries against an unchanged
memory-ID set may reuse a previous top-n list even if recency weights
would have reordered it slightly. On a hit, `last_accessed` is still
updated to `curr_time`, matching official retrieve.

Feature flag
------------
`use_retrieval_cache` / env `USE_RETRIEVAL_CACHE` (default ON). When
off, the public `new_retrieve` is exactly the official implementation.
"""
from __future__ import annotations

import os
import time
from collections import OrderedDict
from datetime import datetime


def _cfg(name, default):
  try:
    import utils
    return getattr(utils, name, default)
  except Exception:
    return default


def cache_enabled():
  flag = _cfg("use_retrieval_cache", None)
  if flag is None:
    raw = os.environ.get("USE_RETRIEVAL_CACHE", "1")
    return str(raw).lower() not in ("0", "false", "no", "off")
  return bool(flag)


def cache_threshold():
  try:
    return float(_cfg("retrieval_cache_threshold", 0.90))
  except (TypeError, ValueError):
    return 0.90


def cache_max_size():
  try:
    return max(1, int(_cfg("retrieval_cache_max_size", 128)))
  except (TypeError, ValueError):
    return 128


def cache_ttl_sec():
  try:
    return float(_cfg("retrieval_cache_ttl_sec", 3600))
  except (TypeError, ValueError):
    return 3600.0


def cosine_similarity(a, b):
  """Cosine similarity with zero-vector / length-mismatch guards.

  Official `cos_sim` divides by `norm(a)*norm(b)` and is undefined for
  zero vectors. This returns 0.0 in those cases so a threshold check
  cannot spuriously hit.
  """
  if a is None or b is None:
    return 0.0
  try:
    n = len(a)
    if n == 0 or n != len(b):
      return 0.0
  except TypeError:
    return 0.0
  dot = 0.0
  na = 0.0
  nb = 0.0
  for x, y in zip(a, b):
    fx = float(x)
    fy = float(y)
    dot += fx * fy
    na += fx * fx
    nb += fy * fy
  if na <= 0.0 or nb <= 0.0:
    return 0.0
  return dot / ((na ** 0.5) * (nb ** 0.5))


def persona_key(persona):
  name = getattr(persona, "name", None)
  if name:
    return str(name)
  scratch = getattr(persona, "scratch", None)
  sname = getattr(scratch, "name", None) if scratch is not None else None
  if sname:
    return str(sname)
  return "persona-%s" % id(persona)


def scored_memory_ids(persona):
  """Node IDs that official `new_retrieve` would score (idle filtered)."""
  a_mem = getattr(persona, "a_mem", None)
  if a_mem is None:
    return []
  ids = []
  for node in list(getattr(a_mem, "seq_event", []) or []) + list(
      getattr(a_mem, "seq_thought", []) or []
  ):
    embedding_key = getattr(node, "embedding_key", "") or ""
    if "idle" in embedding_key:
      continue
    node_id = getattr(node, "node_id", None)
    if node_id is not None:
      ids.append(node_id)
  return ids


def memory_fingerprint(persona):
  ids = scored_memory_ids(persona)
  return (len(ids), tuple(ids))


def _default_embed(text):
  from persona.prompt_template.gpt_structure import get_embedding
  return get_embedding(text)


# persona_key -> OrderedDict[entry_id, entry dict]
_CACHES = {}
_ENTRY_SEQ = 0


def reset_caches():
  """Clear all per-persona caches. Used by tests."""
  _CACHES.clear()


def get_persona_cache(key):
  cache = _CACHES.get(key)
  if cache is None:
    cache = OrderedDict()
    _CACHES[key] = cache
  return cache


def _touch_lru(cache, entry_id):
  if entry_id in cache:
    cache.move_to_end(entry_id)


def _evict_if_needed(cache, max_size):
  while len(cache) > max_size:
    cache.popitem(last=False)


def _entry_expired(entry, now, ttl):
  if ttl is None or ttl < 0:
    return False
  created = entry.get("created_at", 0.0)
  return (now - created) > ttl


def resolve_nodes(persona, memory_ids):
  """Resolve cached IDs to live nodes.

  Returns (nodes, ok). ok is False if any ID is missing; nodes is then [].
  """
  a_mem = getattr(persona, "a_mem", None)
  id_to_node = getattr(a_mem, "id_to_node", None) if a_mem is not None else None
  if id_to_node is None:
    return [], False
  nodes = []
  for memory_id in memory_ids:
    node = id_to_node.get(memory_id)
    if node is None:
      return [], False
    nodes.append(node)
  return nodes, True


def _update_last_accessed(persona, nodes):
  scratch = getattr(persona, "scratch", None)
  curr_time = getattr(scratch, "curr_time", None) if scratch is not None else None
  if curr_time is None:
    return
  for node in nodes:
    try:
      node.last_accessed = curr_time
    except Exception:
      pass


def _sim_time_str(persona):
  scratch = getattr(persona, "scratch", None)
  curr_time = getattr(scratch, "curr_time", None) if scratch is not None else None
  if curr_time is None:
    return None
  if hasattr(curr_time, "strftime"):
    return curr_time.strftime("%Y-%m-%dT%H:%M:%S")
  return str(curr_time)


def lookup_cached_nodes(persona, query_vec, n_count, now=None):
  """Find a valid cache hit for this persona and query vector.

  Returns (nodes, similarity, reason, entry_id).
  reason is 'hit' on success, otherwise a miss/stale reason.
  """
  if now is None:
    now = time.time()
  key = persona_key(persona)
  cache = get_persona_cache(key)
  threshold = cache_threshold()
  ttl = cache_ttl_sec()
  fingerprint = memory_fingerprint(persona)

  if not cache:
    return None, None, "empty_cache", None
  if query_vec is None:
    return None, None, "empty_query", None

  ranked = []
  expired_ids = []
  for entry_id, entry in list(cache.items()):
    if _entry_expired(entry, now, ttl):
      expired_ids.append(entry_id)
      continue
    sim = cosine_similarity(query_vec, entry.get("query_vec"))
    ranked.append((sim, entry_id, entry))
  for entry_id in expired_ids:
    cache.pop(entry_id, None)

  if not ranked and expired_ids:
    return None, None, "expired", None
  if not ranked:
    return None, None, "empty_cache", None

  ranked.sort(key=lambda item: item[0], reverse=True)
  best_sim = ranked[0][0]
  if best_sim < threshold:
    return None, best_sim, "below_threshold", None

  stale_reason = None
  for sim, entry_id, entry in ranked:
    if sim < threshold:
      break
    cached_n = int(entry.get("n_count") or 0)
    if cached_n < int(n_count):
      stale_reason = "n_count_short"
      continue
    if entry.get("fingerprint") != fingerprint:
      cache.pop(entry_id, None)
      stale_reason = "stale_stream"
      continue
    memory_ids = list(entry.get("memory_ids") or [])[: int(n_count)]
    nodes, ok = resolve_nodes(persona, memory_ids)
    if not ok:
      cache.pop(entry_id, None)
      stale_reason = "stale_missing_ids"
      continue
    _touch_lru(cache, entry_id)
    return nodes, sim, "hit", entry_id

  return None, best_sim, stale_reason or "miss", None


def store_entry(persona, query_vec, memory_ids, n_count, now=None):
  global _ENTRY_SEQ
  if now is None:
    now = time.time()
  key = persona_key(persona)
  cache = get_persona_cache(key)
  _ENTRY_SEQ += 1
  entry_id = "e%s" % _ENTRY_SEQ
  cache[entry_id] = {
      "query_vec": list(query_vec) if query_vec is not None else [],
      "memory_ids": list(memory_ids),
      "n_count": int(n_count),
      "fingerprint": memory_fingerprint(persona),
      "created_at": now,
  }
  _evict_if_needed(cache, cache_max_size())
  return entry_id


def retrieve_with_cache(persona, focal_points, n_count=30,
                        official_retrieve=None, embed_fn=None, now=None):
  """Per-focal-point cache around official `new_retrieve`.

  Return shape is identical to official retrieve: dict[str, list[nodes]].
  """
  if official_retrieve is None:
    raise ValueError("official_retrieve is required")
  if embed_fn is None:
    embed_fn = _default_embed
  if now is None:
    now = time.time()

  from persona.cognitive_modules.token_counter import log_retrieve_event

  retrieved = {}
  name = persona_key(persona)
  sim_time = _sim_time_str(persona)
  threshold = cache_threshold()

  if not focal_points:
    return retrieved

  for focal_pt in focal_points:
    t0 = time.perf_counter()
    reason = "miss"
    similarity = None
    hit = False
    nodes = None

    query_text = "" if focal_pt is None else str(focal_pt)
    try:
      query_vec = embed_fn(query_text)
    except Exception:
      query_vec = None
      reason = "embed_error"

    if query_vec is not None:
      nodes, similarity, reason, _entry_id = lookup_cached_nodes(
          persona, query_vec, n_count, now=now
      )
      if reason == "hit" and nodes is not None:
        hit = True
        _update_last_accessed(persona, nodes)
        retrieved[focal_pt] = nodes

    if not hit:
      official = official_retrieve(persona, [focal_pt], n_count)
      # Official keys by the given focal point.
      if isinstance(official, dict) and focal_pt in official:
        nodes = official[focal_pt]
      elif isinstance(official, dict) and len(official) == 1:
        nodes = list(official.values())[0]
      else:
        nodes = official if not isinstance(official, dict) else []
      retrieved[focal_pt] = nodes
      memory_ids = [getattr(n, "node_id", None) for n in (nodes or [])]
      if query_vec is not None:
        store_entry(persona, query_vec, memory_ids, n_count, now=now)
      if reason in (None,):
        reason = "miss"
      if reason == "hit":
        reason = "miss"

    latency_ms = (time.perf_counter() - t0) * 1000.0
    log_retrieve_event(
        persona_name=name,
        hit=hit,
        similarity=similarity,
        threshold=threshold,
        latency_ms=latency_ms,
        n_count=n_count,
        reason=reason,
        focal_preview=query_text[:80],
        sim_time=sim_time,
        cache_enabled=True,
    )

  return retrieved


def retrieve_official_and_log(persona, focal_points, n_count, official_retrieve):
  """Flag-off path: official retrieve only, plus latency log for baselines."""
  from persona.cognitive_modules.token_counter import log_retrieve_event

  t0 = time.perf_counter()
  result = official_retrieve(persona, focal_points, n_count)
  latency_ms = (time.perf_counter() - t0) * 1000.0
  name = persona_key(persona)
  n_focals = len(focal_points or [])
  per = latency_ms / n_focals if n_focals else latency_ms
  for focal_pt in (focal_points or [None]):
    preview = "" if focal_pt is None else str(focal_pt)[:80]
    log_retrieve_event(
        persona_name=name,
        hit=False,
        similarity=None,
        threshold=cache_threshold(),
        latency_ms=per,
        n_count=n_count,
        reason="disabled",
        focal_preview=preview,
        sim_time=_sim_time_str(persona),
        cache_enabled=False,
    )
  return result
