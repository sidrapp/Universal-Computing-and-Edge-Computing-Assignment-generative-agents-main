"""Future intention table, kept separate from the memory stream."""
import json
import os
import uuid
import datetime


VALID_STATUSES = (
    "heard",
    "interested",
    "committed",
    "cancelled",
    "completed",
    "missed",
)

# Status may stay or move along this graph; heard/interested never jump
# to committed unless an accept/promise update says so explicitly.
_ALLOWED_TRANSITIONS = {
    "heard": {"heard", "interested", "committed", "cancelled"},
    "interested": {"interested", "committed", "cancelled", "heard"},
    "committed": {"committed", "cancelled", "completed", "missed"},
    "cancelled": {"cancelled", "heard", "interested", "committed"},
    "completed": {"completed"},
    "missed": {"missed", "cancelled"},
}


def _parse_datetime(value, default=None):
  if value is None or value == "":
    return default
  if isinstance(value, datetime.datetime):
    return value
  text = str(value).strip()
  for fmt in (
      "%Y-%m-%dT%H:%M:%S",
      "%Y-%m-%dT%H:%M",
      "%Y-%m-%d %H:%M:%S",
      "%Y-%m-%d %H:%M",
      "%B %d, %Y, %H:%M:%S",
      "%B %d, %Y, %H:%M",
  ):
    try:
      return datetime.datetime.strptime(text, fmt)
    except ValueError:
      continue
  return default


def _dt_to_str(value):
  if not value:
    return None
  if isinstance(value, datetime.datetime):
    return value.strftime("%Y-%m-%dT%H:%M:%S")
  return str(value)


class IntentionStore(object):
  def __init__(self, path):
    self.path = path
    self.items = []
    self.load(path)

  def load(self, path=None):
    path = path or self.path
    self.path = path
    self.items = []
    if path and os.path.exists(path):
      try:
        with open(path, "r") as infile:
          data = json.load(infile)
        self.items = data.get("intentions", [])
      except Exception:
        self.items = []

  def save(self, path=None):
    path = path or self.path
    if not path:
      return
    folder = os.path.dirname(path)
    if folder and not os.path.exists(folder):
      os.makedirs(folder)
    with open(path, "w") as outfile:
      json.dump({"intentions": self.items}, outfile, indent=2, ensure_ascii=False)

  def all(self):
    return list(self.items)

  def get(self, intention_id):
    for item in self.items:
      if item.get("id") == intention_id:
        return item
    return None

  def active(self):
    return [i for i in self.items
            if i.get("status") in ("heard", "interested", "committed")]

  def find_match(self, title, counterparty=None, start_time=None):
    title_l = (title or "").strip().lower()
    other_l = (counterparty or "").strip().lower()
    start = _parse_datetime(start_time)
    best = None
    for item in self.items:
      if item.get("status") in ("completed", "missed", "cancelled"):
        continue
      score = 0
      item_title = (item.get("title") or "").strip().lower()
      if title_l and title_l in item_title or item_title and item_title in title_l:
        score += 2
      if other_l and other_l == (item.get("counterparty") or "").strip().lower():
        score += 1
      item_start = _parse_datetime(item.get("time"))
      if start and item_start and start.date() == item_start.date():
        score += 1
      if score >= 2:
        best = item
        break
    return best

  def upsert(self, fields, allow_promote=False):
    """Create or update an intention. Returns (item, created, changed).

    allow_promote=True only when the utterance is an explicit accept/promise.
    """
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    incoming_status = fields.get("status") or "heard"
    if incoming_status not in VALID_STATUSES:
      incoming_status = "heard"

    existing = None
    if fields.get("id"):
      existing = self.get(fields["id"])
    if existing is None:
      existing = self.find_match(
          fields.get("title"),
          fields.get("counterparty"),
          fields.get("time"),
      )

    if existing is None:
      item = {
          "id": "int-" + uuid.uuid4().hex[:10],
          "title": fields.get("title") or "unspecified event",
          "time": _dt_to_str(_parse_datetime(fields.get("time"))),
          "end_time": _dt_to_str(_parse_datetime(fields.get("end_time"))),
          "location": fields.get("location") or "",
          "address": fields.get("address") or "",
          "status": incoming_status,
          "preconditions": fields.get("preconditions") or "",
          "counterparty": fields.get("counterparty") or "",
          "notify": list(fields.get("notify") or []),
          "evidence": list(fields.get("evidence") or []),
          "created": now,
          "updated": now,
      }
      # Invitations must not be stored as committed unless explicitly promised.
      if item["status"] == "committed" and not allow_promote:
        item["status"] = "heard"
      self.items.append(item)
      return item, True, True

    changed = False
    for key in ("title", "location", "address", "preconditions", "counterparty"):
      value = fields.get(key)
      if value and value != existing.get(key):
        existing[key] = value
        changed = True
    for key in ("time", "end_time"):
      value = _dt_to_str(_parse_datetime(fields.get(key)))
      if value and value != existing.get(key):
        existing[key] = value
        changed = True
    for ev in fields.get("evidence") or []:
      if ev not in existing.setdefault("evidence", []):
        existing["evidence"].append(ev)
        changed = True
    for name in fields.get("notify") or []:
      if name not in existing.setdefault("notify", []):
        existing["notify"].append(name)
        changed = True

    old_status = existing.get("status") or "heard"
    new_status = incoming_status
    if new_status == "committed" and old_status in ("heard", "interested") and not allow_promote:
      new_status = old_status
    if new_status in _ALLOWED_TRANSITIONS.get(old_status, {old_status}):
      if new_status != old_status:
        existing["status"] = new_status
        changed = True
    if changed:
      existing["updated"] = now
    return existing, False, changed

  def due_on_date(self, when, statuses=None):
    if statuses is None:
      statuses = ("committed", "interested")
    when = _parse_datetime(when)
    if not when:
      return []
    out = []
    for item in self.items:
      if item.get("status") not in statuses:
        continue
      start = _parse_datetime(item.get("time"))
      if start and start.date() == when.date():
        out.append(item)
    out.sort(key=lambda i: _parse_datetime(i.get("time")) or when)
    return out

  def ready_to_depart(self, when, lead_minutes=15):
    when = _parse_datetime(when)
    if not when:
      return []
    out = []
    for item in self.items:
      if item.get("status") != "committed":
        continue
      start = _parse_datetime(item.get("time"))
      if not start:
        continue
      depart = start - datetime.timedelta(minutes=lead_minutes)
      end = _parse_datetime(item.get("end_time")) or start + datetime.timedelta(hours=2)
      if depart <= when <= end:
        out.append(item)
    return out

  def expired_unfinished(self, when):
    when = _parse_datetime(when)
    if not when:
      return []
    out = []
    for item in self.items:
      if item.get("status") != "committed":
        continue
      start = _parse_datetime(item.get("time"))
      if not start:
        continue
      end = _parse_datetime(item.get("end_time")) or start + datetime.timedelta(hours=2)
      if when > end:
        out.append(item)
    return out
