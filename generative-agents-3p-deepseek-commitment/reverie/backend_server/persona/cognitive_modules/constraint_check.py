"""Thin feasibility checks for planned actions (opening hours, occupancy)."""
import datetime

from persona.cognitive_modules.eval_log import log_eval_event

# Only places that are typically closed at night. Homes and parks stay open.
# Hours are inclusive start, exclusive end, in 24h local sim time.
PLACE_HOURS = (
    ("hobbs cafe", 8, 20),
    ("willows market", 8, 19),
    ("pharmacy", 8, 19),
    ("harvey oak supply", 9, 18),
    ("rose and crown pub", 12, 24),
    ("oak hill college", 8, 22),
    ("library", 9, 18),
)

SINGLE_OCCUPANCY_CUES = ("bathroom", "toilet", "restroom", "shower")


def _use_constraint_check():
  try:
    from utils import use_constraint_check
    return bool(use_constraint_check)
  except Exception:
    import os
    return os.environ.get("USE_CONSTRAINT_CHECK", "1").lower() not in (
        "0", "false", "no", "off")


def _is_residence(address):
  # Homes stay open. "Dorm for Oak Hill College" must not inherit campus hours.
  text = (address or "").lower()
  return ("dorm for" in text) or ("apartment" in text)


def place_hours_for(address):
  text = (address or "").lower()
  if _is_residence(address):
    return None, None, None
  segments = [part.strip() for part in text.split(":")]
  for cue, start_hour, end_hour in PLACE_HOURS:
    if cue == "oak hill college":
      # Exact sector only: "the Ville:Oak Hill College:library:..."
      if cue in segments:
        return cue, start_hour, end_hour
      continue
    if cue in text:
      return cue, start_hour, end_hour
  return None, None, None


def is_place_open(address, curr_time):
  cue, start_hour, end_hour = place_hours_for(address)
  if cue is None or curr_time is None:
    return True, None
  hour = curr_time.hour + curr_time.minute / 60.0
  if start_hour <= hour < end_hour:
    return True, None
  reason = "%s is closed at %s (open %02d:00-%02d:00)" % (
      cue, curr_time.strftime("%H:%M"), start_hour, end_hour)
  return False, reason


def is_single_occupancy_blocked(persona, maze, personas, address):
  text = (address or "").lower()
  if not any(cue in text for cue in SINGLE_OCCUPANCY_CUES):
    return False, None
  tile = getattr(persona.scratch, "curr_tile", None)
  # We only block entering a destination tile already occupied by someone else.
  # Occupancy of the destination is approximated by another persona whose
  # act_address matches this bathroom/object and who is already there.
  for name, other in (personas or {}).items():
    if other is persona or name == persona.name:
      continue
    other_addr = getattr(other.scratch, "act_address", "") or ""
    if other_addr.lower() == (address or "").lower():
      other_tile = getattr(other.scratch, "curr_tile", None)
      planned = getattr(other.scratch, "planned_path", None) or []
      if other_tile and not planned:
        return True, "%s is already using %s" % (name, address)
  return False, None


def check_action_feasible(persona, maze, personas, address, curr_time=None):
  """Return (ok, reason, recovery) where recovery is 'wait' or None."""
  if not _use_constraint_check():
    return True, None, None
  curr_time = curr_time or getattr(persona.scratch, "curr_time", None)
  address = address or getattr(persona.scratch, "act_address", "")
  if not address or address.startswith("<"):
    return True, None, None

  open_ok, reason = is_place_open(address, curr_time)
  if not open_ok:
    log_eval_event(
        "constraint_blocked",
        persona.scratch.name,
        {"address": address, "reason": reason, "recovery": "wait"},
        sim_time=curr_time,
    )
    return False, reason, "wait"

  occ_blocked, occ_reason = is_single_occupancy_blocked(
      persona, maze, personas, address)
  if occ_blocked:
    log_eval_event(
        "constraint_blocked",
        persona.scratch.name,
        {"address": address, "reason": occ_reason, "recovery": "wait"},
        sim_time=curr_time,
    )
    return False, occ_reason, "wait"
  return True, None, None


def apply_constraint_to_current_action(persona, maze, personas):
  """If the current action is infeasible, convert it into a short wait."""
  ok, reason, recovery = check_action_feasible(
      persona, maze, personas, persona.scratch.act_address)
  if ok or recovery != "wait":
    return False
  tile = persona.scratch.curr_tile
  if not tile:
    return False
  wait_desc = "waiting because %s" % reason
  persona.scratch.add_new_action(
      "<waiting> %s %s" % (tile[0], tile[1]),
      10,
      wait_desc,
      "⌛",
      (persona.name, "waiting", reason),
      None, None, None, None,
      None, None, (None, None, None),
  )
  return True
