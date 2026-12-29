"""JSONL logs for long-horizon commitment and constraint evaluation."""
import datetime
import json
import os

_LOG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "logs", "commitment_eval.jsonl"
)


def log_eval_event(event_type, persona_name, payload=None, sim_time=None):
  record = {
      "time": datetime.datetime.now().isoformat(timespec="seconds"),
      "sim_time": None,
      "persona": persona_name,
      "event_type": event_type,
  }
  if sim_time is not None:
    if hasattr(sim_time, "strftime"):
      record["sim_time"] = sim_time.strftime("%Y-%m-%dT%H:%M:%S")
    else:
      record["sim_time"] = str(sim_time)
  if payload:
    record.update(payload)
  try:
    path = os.path.abspath(_LOG_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as outfile:
      outfile.write(json.dumps(record, ensure_ascii=False) + "\n")
  except Exception as exc:
    print("[eval_log] failed to write log: %s" % exc)
