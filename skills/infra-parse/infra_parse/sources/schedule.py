from pathlib import Path

from ..model import Graph, TimeRule
from ..yaml_docs import files, read_docs, repo_docs

DAYS = {"MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED", "THURSDAY": "THU",
        "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN"}


def read(repo, vars):
    repo = Path(repo)
    rules = []
    for path in files(repo, [".github/workflows/*.yml", ".github/workflows/*.yaml"]):
        for doc in read_docs(path)[:1]:
            rules.extend(_workflow(path.name, doc))
    for _, doc in repo_docs(repo):
        reader = READERS.get(doc.get("kind"))
        if reader:
            rules.extend(reader(doc))
    return Graph(rules=tuple(rules))


def _workflow(name, doc):
    on = doc.get("on")
    entries = on.get("schedule") if isinstance(on, dict) else None
    return [TimeRule("workflow:%s" % name, "fire", "UTC", str(e["cron"]))
            for e in entries or [] if isinstance(e, dict) and "cron" in e]


def _name(doc):
    return str((doc.get("metadata") or {}).get("name", ""))


def _automation(doc):
    if not str(doc.get("apiVersion", "")).startswith("deploy.cloud.google.com/"):
        return []
    found = []
    for rule in doc.get("rules") or []:
        timed = (rule or {}).get("timedPromoteReleaseRule")
        if timed and timed.get("schedule"):
            found.append(TimeRule("automation:%s" % _name(doc), "fire", str(timed.get("timeZone") or "UTC"),
                                  str(timed["schedule"])))
    return found


def _policy(doc):
    if not str(doc.get("apiVersion", "")).startswith("deploy.cloud.google.com/"):
        return []
    found = []
    for rule in doc.get("rules") or []:
        restriction = (rule or {}).get("rolloutRestriction")
        if not restriction:
            continue
        windows = restriction.get("timeWindows") or {}
        spans = tuple(
            ("weekly", ",".join(DAYS.get(str(d).upper(), str(d)) for d in w.get("daysOfWeek") or DAYS),
             str(w.get("startTime", "00:00")), str(w.get("endTime", "24:00")))
            for w in windows.get("weeklyWindows") or []
        ) + tuple(
            ("once", _moment(w, "start"), _moment(w, "end")) for w in windows.get("oneTimeWindows") or []
        )
        kind = "allow" if restriction.get("invert") else "block"
        found.append(TimeRule("policy:%s" % _name(doc), kind, str(windows.get("timeZone") or "UTC"), "", spans))
    return found


def _moment(window, side):
    if window.get(side):
        return str(window[side])
    date, time = window.get("%sDate" % side), window.get("%sTime" % side)
    return " ".join(str(v) for v in (date, time) if v)


def _cron_job(doc):
    spec = doc.get("spec") or {}
    if not spec.get("schedule"):
        return []
    meta = doc.get("metadata") or {}
    source = "k8s:CronJob/%s/%s" % (meta.get("namespace") or "default", meta.get("name"))
    return [TimeRule(source, "fire", str(spec.get("timeZone") or "UTC"), str(spec["schedule"]))]


READERS = {"Automation": _automation, "DeployPolicy": _policy, "CronJob": _cron_job}
