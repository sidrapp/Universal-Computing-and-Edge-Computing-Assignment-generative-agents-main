"""Prospective memory and commitment management.

Keeps a future-intention table separate from the memory stream, injects
due commitments into daily plans, forces departure when the lead time
arrives, and records evaluation events.
"""
import datetime
import json
import os
import re

from persona.cognitive_modules.eval_log import log_eval_event
from persona.memory_structures.intention_store import (
    IntentionStore, _parse_datetime, _dt_to_str)


LEAD_MINUTES = 15

COMMITMENT_CUES = (
    "invite", "invitation", "party", "valentine", "meetup", "meet up",
    "meet at", "meeting", "promised", "promise", "i'll go", "i will go",
    "i'll come", "i will come", "i'll be there", "i will be there",
    "see you", "appointment", "gathering", "attend", "coming to",
    "cancel", "reschedule", "postpone", "can't make", "cannot make",
    "overtime", "have to work",
)


def use_commitment():
  try:
    from utils import use_commitment as flag
    return bool(flag)
  except Exception:
    return os.environ.get("USE_COMMITMENT", "1").lower() not in (
        "0", "false", "no", "off")


def _has_cues(text):
  lowered = (text or "").lower()
  return any(cue in lowered for cue in COMMITMENT_CUES)


def _ensure_store(persona):
  if not hasattr(persona, "intentions") or persona.intentions is None:
    persona.intentions = IntentionStore(None)
  return persona.intentions


def _format_when(item):
  start = _parse_datetime(item.get("time"))
  if not start:
    return "an unspecified time"
  return start.strftime("%I:%M %p").lstrip("0")


def _intent_desc(item):
  loc = item.get("location") or "the agreed place"
  return "going to %s for %s" % (loc, item.get("title") or "a commitment")


def resolve_intention_address(persona, item):
  """Map a free-text location onto a spatial-memory address, without an LLM."""
  stored = item.get("address") or ""
  if stored.count(":") >= 2:
    return stored
  loc = (item.get("location") or item.get("title") or "").lower()
  loc = loc.replace("'s", " ").replace(",", " ")
  tokens = [tok for tok in loc.split() if len(tok) >= 4]
  tree = getattr(getattr(persona, "s_mem", None), "tree", None) or {}
  best = None
  best_score = 0
  for world, sectors in tree.items():
    for sector, arenas in (sectors or {}).items():
      for arena, objs in (arenas or {}).items():
        blob = " ".join([str(world), str(sector), str(arena)]).lower()
        score = 0
        if loc and loc.strip() and loc.strip() in blob:
          score = 5 + len(loc.strip())
        else:
          for tok in tokens:
            if tok in blob:
              score += 2
        if score > best_score:
          best_score = score
          obj = objs[0] if isinstance(objs, list) and objs else ""
          if obj:
            best = "%s:%s:%s:%s" % (world, sector, arena, obj)
          else:
            best = "%s:%s:%s" % (world, sector, arena)
  return best if best_score >= 2 else None


def _already_acting_on(persona, item):
  desc = (persona.scratch.act_description or "").lower()
  title = (item.get("title") or "").lower()
  loc = (item.get("location") or "").lower()
  # Only the current action description counts; a leftover address from an
  # earlier visit must not mark the commitment completed or skip a trigger.
  if title and (title in desc or title[:20] in desc):
    return True
  if loc and loc in desc:
    return True
  return False


def _extract_json_payload(text):
  if not text:
    return None
  text = text.strip()
  try:
    return json.loads(text)
  except Exception:
    pass
  match = re.search(r"\{.*\}", text, re.S)
  if match:
    try:
      return json.loads(match.group(0))
    except Exception:
      return None
  return None


def _classify_text(persona, text, other_name=None):
  """One short LLM call. Returns a dict or None."""
  from persona.prompt_template.gpt_structure import ChatGPT_single_request

  curr = persona.scratch.curr_time
  curr_s = curr.strftime("%Y-%m-%d %H:%M") if curr else "unknown"
  other = other_name or "the other person"
  prompt = (
      "Extract any future invitation, appointment, or commitment from the text.\n"
      "Current time: %s. Speaker/owner: %s. Other person: %s.\n"
      "Text:\n\"\"\"%s\"\"\"\n\n"
      "Return only JSON with keys:\n"
      "speech_act: one of invite, accept, interest, decline, reschedule, cancel, none\n"
      "title: short event name or empty\n"
      "time: YYYY-MM-DDTHH:MM:SS or empty if unknown\n"
      "end_time: YYYY-MM-DDTHH:MM:SS or empty\n"
      "location: place name or empty\n"
      "counterparty: the other person involved or empty\n"
      "If nothing relevant, use speech_act=none."
      % (curr_s, persona.scratch.name, other, text)
  )
  try:
    raw = ChatGPT_single_request(prompt)
  except Exception as exc:
    print("[commitment] classify failed: %s" % exc)
    return None
  data = _extract_json_payload(raw)
  if not isinstance(data, dict):
    return None
  act = (data.get("speech_act") or "none").strip().lower()
  if act in ("", "none", "null"):
    return None
  data["speech_act"] = act
  return data


def _status_for_act(speech_act):
  if speech_act == "accept":
    return "committed", True
  if speech_act == "interest":
    return "interested", False
  if speech_act in ("decline", "cancel"):
    return "cancelled", False
  if speech_act == "reschedule":
    return "committed", True
  if speech_act == "invite":
    return "heard", False
  return "heard", False


def _apply_classification(persona, data, evidence, speech_act=None):
  store = _ensure_store(persona)
  speech_act = speech_act or data.get("speech_act") or "invite"
  status, allow_promote = _status_for_act(speech_act)
  fields = {
      "title": data.get("title") or data.get("event") or "social event",
      "time": data.get("time") or None,
      "end_time": data.get("end_time") or None,
      "location": data.get("location") or "",
      "counterparty": data.get("counterparty") or "",
      "status": status,
      "evidence": [evidence] if evidence else [],
  }
  if speech_act in ("cancel", "reschedule", "decline"):
    other = fields["counterparty"]
    if other and other not in fields.setdefault("notify", []):
      fields["notify"].append(other)
  item, created, changed = store.upsert(fields, allow_promote=allow_promote)
  if created or changed:
    event_type = "intention_created" if created else "intention_updated"
    if speech_act in ("cancel", "decline"):
      event_type = "intention_cancelled"
    elif speech_act == "reschedule":
      event_type = "intention_rescheduled"
    log_eval_event(
        event_type,
        persona.scratch.name,
        {
            "intention_id": item.get("id"),
            "status": item.get("status"),
            "speech_act": speech_act,
            "title": item.get("title"),
            "time": item.get("time"),
            "location": item.get("location"),
            "counterparty": item.get("counterparty"),
            "notify": item.get("notify") or [],
        },
        sim_time=persona.scratch.curr_time,
    )
    if item.get("status") == "cancelled" and item.get("notify"):
      _add_notify_intention(persona, item)
  return item


def _add_notify_intention(persona, cancelled_item):
  other = (cancelled_item.get("notify") or [None])[0]
  if not other:
    return
  fields = {
      "title": "tell %s that %s is cancelled or changed" % (
          other, cancelled_item.get("title") or "the plan"),
      "time": _dt_to_str(persona.scratch.curr_time),
      "location": "",
      "counterparty": other,
      "status": "committed",
      "evidence": ["auto-created notify after cancel/reschedule"],
  }
  item, created, changed = _ensure_store(persona).upsert(
      fields, allow_promote=True)
  if created or changed:
    log_eval_event(
        "notify_needed",
        persona.scratch.name,
        {"intention_id": item.get("id"), "notify": other,
         "about": cancelled_item.get("id")},
        sim_time=persona.scratch.curr_time,
    )


def extract_commitments_from_text(persona, text, other_name=None, source="text"):
  if not use_commitment() or not _has_cues(text):
    return None
  data = _classify_text(persona, text, other_name=other_name)
  if not data:
    return None
  evidence = "[%s] %s" % (source, text[:240])
  return _apply_classification(persona, data, evidence)


def extract_commitments_from_convo(init_persona, target_persona, convo):
  if not use_commitment() or not convo:
    return
  lines = []
  for row in convo:
    if not row:
      continue
    if isinstance(row, (list, tuple)) and len(row) >= 2:
      lines.append("%s: %s" % (row[0], row[1]))
    else:
      lines.append(str(row))
  transcript = "\n".join(lines)
  if not _has_cues(transcript):
    return
  for persona, other in (
      (init_persona, target_persona.scratch.name),
      (target_persona, init_persona.scratch.name),
  ):
    data = _classify_text(persona, transcript, other_name=other)
    if not data:
      continue
    if not data.get("counterparty"):
      data["counterparty"] = other
    _apply_classification(
        persona, data, "[dialogue]\n" + transcript[:500])


def inject_commitments_into_daily_req(persona):
  if not use_commitment():
    return
  store = _ensure_store(persona)
  curr = persona.scratch.curr_time
  due = store.due_on_date(curr, statuses=("committed",))
  also = store.due_on_date(curr, statuses=("interested",))
  if not due and not also:
    return
  if persona.scratch.daily_req is None:
    persona.scratch.daily_req = []
  existing = [str(x).lower() for x in persona.scratch.daily_req]
  for item in due:
    line = "attend %s at %s at %s" % (
        item.get("title") or "the commitment",
        _format_when(item),
        item.get("location") or "the agreed place",
    )
    if line.lower() not in existing:
      persona.scratch.daily_req.append(line)
      existing.append(line.lower())
      log_eval_event(
          "daily_plan_injected",
          persona.scratch.name,
          {"intention_id": item.get("id"), "line": line, "status": "committed"},
          sim_time=curr,
      )
  for item in also:
    line = "if possible, consider attending %s at %s" % (
        item.get("title") or "the event", _format_when(item))
    if line.lower() not in existing:
      persona.scratch.daily_req.append(line)
      existing.append(line.lower())
      log_eval_event(
          "daily_plan_injected",
          persona.scratch.name,
          {"intention_id": item.get("id"), "line": line, "status": "interested"},
          sim_time=curr,
      )


def splice_commitments_into_schedule(persona):
  """Force committed blocks onto the 1440-minute schedule after hourly planning."""
  if not use_commitment():
    return
  store = _ensure_store(persona)
  curr = persona.scratch.curr_time
  due = store.due_on_date(curr, statuses=("committed",))
  if not due or not persona.scratch.f_daily_schedule:
    return
  day_start = datetime.datetime(
      curr.year, curr.month, curr.day, 0, 0, 0)
  for item in due:
    start = _parse_datetime(item.get("time"))
    if not start or start.date() != curr.date():
      continue
    end = _parse_datetime(item.get("end_time")) or start + datetime.timedelta(hours=2)
    start_min = max(0, int((start - day_start).total_seconds() // 60))
    end_min = min(1440, int((end - day_start).total_seconds() // 60))
    duration = max(10, end_min - start_min)
    desc = _intent_desc(item)
    _insert_schedule_block(persona.scratch.f_daily_schedule, start_min, duration, desc)
    if persona.scratch.f_daily_schedule_hourly_org:
      _insert_schedule_block(
          persona.scratch.f_daily_schedule_hourly_org, start_min, duration, desc)
    log_eval_event(
        "schedule_spliced",
        persona.scratch.name,
        {"intention_id": item.get("id"), "start_min": start_min,
         "duration": duration, "description": desc},
        sim_time=curr,
    )


def _insert_schedule_block(schedule, start_min, duration, description):
  """Insert a block into a [[desc, minutes], ...] schedule that should sum to 1440."""
  if not schedule:
    schedule.append([description, duration])
    return
  cursor = 0
  new_sched = []
  end_min = start_min + duration
  inserted = False
  for desc, dur in schedule:
    block_start = cursor
    block_end = cursor + int(dur)
    cursor = block_end
    if block_end <= start_min or block_start >= end_min:
      new_sched.append([desc, int(dur)])
      continue
    # overlap: keep the prefix, drop or shrink the conflict, keep the suffix
    if block_start < start_min:
      new_sched.append([desc, start_min - block_start])
    if not inserted:
      new_sched.append([description, duration])
      inserted = True
    if block_end > end_min:
      new_sched.append([desc, block_end - end_min])
  if not inserted:
    new_sched.append([description, duration])
  # normalize total to 1440
  total = sum(int(d) for _, d in new_sched)
  if total < 1440:
    new_sched.append(["sleeping", 1440 - total])
  elif total > 1440:
    overflow = total - 1440
    for i in range(len(new_sched) - 1, -1, -1):
      if new_sched[i][0] == description:
        continue
      take = min(overflow, new_sched[i][1] - 1) if new_sched[i][1] > 1 else 0
      if take > 0:
        new_sched[i][1] -= take
        overflow -= take
      if overflow <= 0:
        break
  schedule[:] = [row for row in new_sched if row[1] > 0]


def mark_due_misses(persona):
  if not use_commitment():
    return
  store = _ensure_store(persona)
  curr = persona.scratch.curr_time
  for item in store.expired_unfinished(curr):
    if _already_acting_on(persona, item):
      item["status"] = "completed"
      log_eval_event(
          "intention_completed",
          persona.scratch.name,
          {"intention_id": item.get("id"), "title": item.get("title")},
          sim_time=curr,
      )
    else:
      item["status"] = "missed"
      current = persona.scratch.act_description
      log_eval_event(
          "intention_missed",
          persona.scratch.name,
          {"intention_id": item.get("id"), "title": item.get("title"),
           "was_doing": current},
          sim_time=curr,
      )
    item["updated"] = _dt_to_str(datetime.datetime.now())


def maybe_force_commitment_action(persona, maze=None):
  """If a committed event's departure time has arrived, cut in a new action."""
  if not use_commitment():
    return False
  if persona.scratch.act_event and persona.scratch.act_event[1] == "chat with":
    return False
  store = _ensure_store(persona)
  curr = persona.scratch.curr_time
  due = store.ready_to_depart(curr, lead_minutes=LEAD_MINUTES)
  if not due:
    return False
  item = due[0]
  if _already_acting_on(persona, item):
    return False
  desc = _intent_desc(item)
  current = persona.scratch.act_description or ""
  log_eval_event(
      "commitment_triggered",
      persona.scratch.name,
      {"intention_id": item.get("id"), "title": item.get("title"),
       "preempted": current, "action": desc},
      sim_time=curr,
  )
  if current and not _already_acting_on(persona, item):
    log_eval_event(
        "conflict_detected",
        persona.scratch.name,
        {"intention_id": item.get("id"), "kept": item.get("title"),
         "displaced": current},
        sim_time=curr,
    )
  start = _parse_datetime(item.get("time")) or curr
  end = _parse_datetime(item.get("end_time")) or start + datetime.timedelta(hours=2)
  dura = max(10, int((end - curr).total_seconds() // 60))
  loc = item.get("location") or "the agreed place"
  address = resolve_intention_address(persona, item)
  if not address:
    # Without a grounded address, keep the current action and rely on the
    # spliced daily schedule for the next determine cycle.
    log_eval_event(
        "commitment_unresolved_address",
        persona.scratch.name,
        {"intention_id": item.get("id"), "location": loc},
        sim_time=curr,
    )
    return False
  item["address"] = address
  persona.scratch.add_new_action(
      address,
      dura,
      desc,
      "🏃",
      (persona.name, "attend", item.get("title") or loc),
      None, None, None, None,
      None, None, (None, None, None),
  )
  return True


def mark_completed_if_arrived(persona):
  if not use_commitment():
    return
  store = _ensure_store(persona)
  curr = persona.scratch.curr_time
  for item in store.ready_to_depart(curr, lead_minutes=0):
    if item.get("status") != "committed":
      continue
    if _already_acting_on(persona, item):
      planned = persona.scratch.planned_path or []
      if not planned:
        item["status"] = "completed"
        item["updated"] = _dt_to_str(datetime.datetime.now())
        log_eval_event(
            "intention_completed",
            persona.scratch.name,
            {"intention_id": item.get("id"), "title": item.get("title")},
            sim_time=curr,
        )
