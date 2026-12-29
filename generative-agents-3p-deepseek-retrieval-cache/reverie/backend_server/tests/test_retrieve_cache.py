#!/usr/bin/env python
"""Offline logic tests for the retrieval cache and token counter.

Does not start a simulation, does not call DeepSeek, and does not load
MiniLM or sentence-transformers. Fake vectors and fake memory IDs only.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND not in sys.path:
  sys.path.insert(0, BACKEND)

from persona.cognitive_modules import retrieve_cache as rc
from persona.cognitive_modules import token_counter as tc


class FakeNode(object):
  def __init__(self, node_id, embedding_key="memory"):
    self.node_id = node_id
    self.embedding_key = embedding_key
    self.last_accessed = None


class FakePersona(object):
  def __init__(self, name, nodes):
    self.name = name
    self.scratch = SimpleNamespace(name=name, curr_time="2023-02-13T09:30:00")
    id_to_node = {n.node_id: n for n in nodes}
    self.a_mem = SimpleNamespace(
        seq_event=list(nodes),
        seq_thought=[],
        id_to_node=id_to_node,
    )


class CacheAndCounterTests(unittest.TestCase):
  def setUp(self):
    rc.reset_caches()
    tc.reset_counters()
    self._tmpdir = tempfile.TemporaryDirectory()
    tc.LLM_LOG_PATH = os.path.join(self._tmpdir.name, "llm_usage.jsonl")
    tc.RETRIEVE_LOG_PATH = os.path.join(self._tmpdir.name, "retrieve_cache.jsonl")
    self.official_calls = []

  def tearDown(self):
    self._tmpdir.cleanup()
    rc.reset_caches()
    tc.reset_counters()

  def _nodes(self, prefix="n", k=3):
    return [FakeNode("%s%d" % (prefix, i)) for i in range(k)]

  def _official(self, result_nodes):
    def official_retrieve(persona, focal_points, n_count=30):
      self.official_calls.append(
          (persona.name, list(focal_points), n_count)
      )
      out = {}
      for fp in focal_points:
        out[fp] = list(result_nodes)[:n_count]
      return out
    return official_retrieve

  def _embed(self, table):
    def embed_fn(text):
      if text in table:
        return list(table[text])
      # unseen queries get a far-away vector unless listed
      return [0.0, 0.0, 1.0]
    return embed_fn

  # ---- cosine ----------------------------------------------------------

  def test_cosine_identical_and_orthogonal(self):
    self.assertAlmostEqual(rc.cosine_similarity([1, 0], [1, 0]), 1.0)
    self.assertAlmostEqual(rc.cosine_similarity([1, 0], [0, 1]), 0.0)
    self.assertAlmostEqual(rc.cosine_similarity([3, 4], [6, 8]), 1.0)

  def test_cosine_zero_vector_and_mismatch(self):
    self.assertEqual(rc.cosine_similarity([0, 0, 0], [1, 0, 0]), 0.0)
    self.assertEqual(rc.cosine_similarity([0, 0], [0, 0]), 0.0)
    self.assertEqual(rc.cosine_similarity([1, 0], [1, 0, 0]), 0.0)
    self.assertEqual(rc.cosine_similarity([], [1]), 0.0)
    self.assertEqual(rc.cosine_similarity(None, [1, 0]), 0.0)
    self.assertEqual(rc.cosine_similarity([1, 0], None), 0.0)

  # ---- miss then hit ---------------------------------------------------

  def test_miss_calls_official_then_hit_skips_it(self):
    nodes = self._nodes()
    persona = FakePersona("Isabella Rodriguez", nodes)
    embed = self._embed({"q1": [1.0, 0.0, 0.0], "q1-similar": [0.99, 0.01, 0.0]})
    official = self._official(nodes)

    first = rc.retrieve_with_cache(
        persona, ["q1"], n_count=3,
        official_retrieve=official, embed_fn=embed,
    )
    self.assertEqual(len(self.official_calls), 1)
    self.assertEqual([n.node_id for n in first["q1"]], ["n0", "n1", "n2"])

    second = rc.retrieve_with_cache(
        persona, ["q1-similar"], n_count=3,
        official_retrieve=official, embed_fn=embed,
    )
    self.assertEqual(len(self.official_calls), 1, "hit path must skip official scoring")
    self.assertEqual([n.node_id for n in second["q1-similar"]], ["n0", "n1", "n2"])
    self.assertTrue(all(n.last_accessed == "2023-02-13T09:30:00" for n in second["q1-similar"]))

  def test_below_threshold_is_miss(self):
    nodes = self._nodes()
    persona = FakePersona("Maria Lopez", nodes)
    embed = self._embed({"q1": [1.0, 0.0, 0.0], "other": [0.0, 1.0, 0.0]})
    official = self._official(nodes)
    rc.retrieve_with_cache(persona, ["q1"], 3, official, embed)
    rc.retrieve_with_cache(persona, ["other"], 3, official, embed)
    self.assertEqual(len(self.official_calls), 2)

  def test_empty_cache_and_empty_focal_points(self):
    persona = FakePersona("Klaus Mueller", self._nodes())
    official = self._official(persona.a_mem.seq_event)
    out = rc.retrieve_with_cache(
        persona, [], n_count=3,
        official_retrieve=official,
        embed_fn=self._embed({}),
    )
    self.assertEqual(out, {})
    self.assertEqual(self.official_calls, [])

  # ---- isolation and invalidation -------------------------------------

  def test_cache_is_per_persona(self):
    nodes_a = self._nodes("a")
    nodes_b = self._nodes("b")
    a = FakePersona("Isabella Rodriguez", nodes_a)
    b = FakePersona("Maria Lopez", nodes_b)
    embed = self._embed({"same-query": [1.0, 0.0, 0.0]})
    rc.retrieve_with_cache(a, ["same-query"], 3, self._official(nodes_a), embed)
    calls_before = len(self.official_calls)
    # B has a different memory map; a global cache would either leak A's
    # IDs or fail resolution. A per-persona cache must miss and call official.
    out = rc.retrieve_with_cache(b, ["same-query"], 3, self._official(nodes_b), embed)
    self.assertEqual(len(self.official_calls), calls_before + 1)
    self.assertEqual([n.node_id for n in out["same-query"]], ["b0", "b1", "b2"])
    # A still hits on its own cache without another official call.
    before = len(self.official_calls)
    rc.retrieve_with_cache(a, ["same-query"], 3, self._official(nodes_a), embed)
    self.assertEqual(len(self.official_calls), before)

  def test_missing_ids_invalidate(self):
    nodes = self._nodes()
    persona = FakePersona("Isabella Rodriguez", nodes)
    embed = self._embed({"q": [1.0, 0.0, 0.0]})
    rc.retrieve_with_cache(persona, ["q"], 3, self._official(nodes), embed)
    del persona.a_mem.id_to_node["n1"]
    before = len(self.official_calls)
    # Official now returns the remaining nodes.
    remaining = [n for n in nodes if n.node_id != "n1"]
    rc.retrieve_with_cache(persona, ["q"], 3, self._official(remaining), embed)
    self.assertEqual(len(self.official_calls), before + 1)
    # Stale entry should have been dropped.
    key = rc.persona_key(persona)
    for entry in rc.get_persona_cache(key).values():
      self.assertNotIn("n1", entry["memory_ids"])

  def test_stream_growth_invalidates(self):
    nodes = self._nodes()
    persona = FakePersona("Isabella Rodriguez", nodes)
    embed = self._embed({"q": [1.0, 0.0, 0.0]})
    rc.retrieve_with_cache(persona, ["q"], 3, self._official(nodes), embed)
    new_node = FakeNode("n99")
    persona.a_mem.seq_event.append(new_node)
    persona.a_mem.id_to_node["n99"] = new_node
    before = len(self.official_calls)
    grown = nodes + [new_node]
    rc.retrieve_with_cache(persona, ["q"], 3, self._official(grown), embed)
    self.assertEqual(len(self.official_calls), before + 1)

  def test_idle_memory_does_not_change_fingerprint(self):
    nodes = self._nodes()
    persona = FakePersona("Isabella Rodriguez", nodes)
    idle = FakeNode("idle1", embedding_key="Isabella is idle")
    persona.a_mem.seq_event.append(idle)
    persona.a_mem.id_to_node["idle1"] = idle
    fp1 = rc.memory_fingerprint(persona)
    # adding another idle should not change the scored-ID fingerprint
    idle2 = FakeNode("idle2", embedding_key="idle")
    persona.a_mem.seq_event.append(idle2)
    persona.a_mem.id_to_node["idle2"] = idle2
    self.assertEqual(fp1, rc.memory_fingerprint(persona))

  def test_n_count_short_is_miss_larger_is_hit_prefix(self):
    nodes = self._nodes("n", k=5)
    persona = FakePersona("Klaus Mueller", nodes)
    embed = self._embed({"q": [1.0, 0.0, 0.0]})
    rc.retrieve_with_cache(persona, ["q"], 3, self._official(nodes), embed)
    before = len(self.official_calls)
    rc.retrieve_with_cache(persona, ["q"], 5, self._official(nodes), embed)
    self.assertEqual(len(self.official_calls), before + 1)
    out = rc.retrieve_with_cache(persona, ["q"], 2, self._official(nodes), embed)
    self.assertEqual(len(self.official_calls), before + 1)
    self.assertEqual([n.node_id for n in out["q"]], ["n0", "n1"])

  def test_ttl_expiry(self):
    nodes = self._nodes()
    persona = FakePersona("Maria Lopez", nodes)
    embed = self._embed({"q": [1.0, 0.0, 0.0]})
    original_ttl = rc.cache_ttl_sec
    rc.cache_ttl_sec = lambda: 10.0
    try:
      rc.retrieve_with_cache(
          persona, ["q"], 3, self._official(nodes), embed, now=100.0
      )
      before = len(self.official_calls)
      # Within TTL: hit
      rc.retrieve_with_cache(
          persona, ["q"], 3, self._official(nodes), embed, now=109.0
      )
      self.assertEqual(len(self.official_calls), before)
      # Past TTL: miss
      rc.retrieve_with_cache(
          persona, ["q"], 3, self._official(nodes), embed, now=111.0
      )
      self.assertEqual(len(self.official_calls), before + 1)
    finally:
      rc.cache_ttl_sec = original_ttl

  def test_lru_eviction(self):
    nodes = self._nodes()
    persona = FakePersona("Isabella Rodriguez", nodes)
    original_max = rc.cache_max_size
    rc.cache_max_size = lambda: 2
    try:
      def embed_fn(text):
        # nearly orthogonal unit-ish vectors by index
        idx = int(text[1:])
        vec = [0.0, 0.0, 0.0]
        vec[idx % 3] = 1.0 + idx * 0.01
        return vec
      official = self._official(nodes)
      for i in range(3):
        rc.retrieve_with_cache(persona, ["q%d" % i], 3, official, embed_fn)
      cache = rc.get_persona_cache(rc.persona_key(persona))
      self.assertEqual(len(cache), 2)
    finally:
      rc.cache_max_size = original_max

  # ---- flag ------------------------------------------------------------

  def test_flag_off_is_exactly_official_result(self):
    nodes = self._nodes()
    persona = FakePersona("Isabella Rodriguez", nodes)
    official = self._official(nodes)
    out = rc.retrieve_official_and_log(persona, ["alpha", "beta"], 3, official)
    self.assertEqual(list(out.keys()), ["alpha", "beta"])
    self.assertEqual(len(self.official_calls), 1)
    self.assertEqual(self.official_calls[0], ("Isabella Rodriguez", ["alpha", "beta"], 3))
    # No cache writes on the disabled path.
    self.assertEqual(len(rc.get_persona_cache(rc.persona_key(persona))), 0)

  # ---- token counter ---------------------------------------------------

  def test_token_counter_uses_usage_and_allows_missing(self):
    rec = tc.log_llm_completion(
        {"usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
         "model": "deepseek-flash"},
        model="deepseek-flash",
    )
    self.assertEqual(rec["prompt_tokens"], 10)
    self.assertEqual(rec["completion_tokens"], 4)
    self.assertEqual(rec["total_tokens"], 14)
    self.assertEqual(rec["call_index"], 1)

    rec2 = tc.log_llm_completion({"choices": [{"message": {"content": "hi"}}]})
    self.assertIsNone(rec2["prompt_tokens"])
    self.assertIsNone(rec2["completion_tokens"])
    self.assertIsNone(rec2["total_tokens"])
    self.assertEqual(rec2["call_index"], 2)
    self.assertEqual(tc.get_counters()["call_count"], 2)
    self.assertEqual(tc.get_counters()["prompt_tokens"], 10)

    with open(tc.LLM_LOG_PATH) as fh:
      raw = fh.read()
    self.assertNotIn("sk-", raw)
    self.assertNotIn("API_KEY", raw)
    self.assertNotIn("DEEPSEEK_API_KEY", raw)
    lines = [json.loads(l) for l in raw.splitlines()]
    self.assertEqual(len(lines), 2)

  def test_retrieve_log_written(self):
    nodes = self._nodes()
    persona = FakePersona("Isabella Rodriguez", nodes)
    embed = self._embed({"q": [1.0, 0.0, 0.0]})
    rc.retrieve_with_cache(persona, ["q"], 3, self._official(nodes), embed)
    rc.retrieve_with_cache(persona, ["q"], 3, self._official(nodes), embed)
    with open(tc.RETRIEVE_LOG_PATH) as fh:
      rows = [json.loads(l) for l in fh]
    self.assertEqual(rows[0]["hit"], False)
    self.assertEqual(rows[1]["hit"], True)
    self.assertEqual(rows[1]["persona"], "Isabella Rodriguez")
    self.assertIn("latency_ms", rows[1])
    self.assertGreaterEqual(rows[1]["similarity"], 0.90)


if __name__ == "__main__":
  unittest.main(verbosity=2)
