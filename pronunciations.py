"""Persistent, shared pronunciation rules for English synthesis."""
import io
import json
import re
import threading
import uuid
import zipfile
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file


bp = Blueprint("pronunciations", __name__, url_prefix="/pronunciations")
_lock = threading.Lock()
MAX_RULES = 500
MAX_BYTES = 2 * 1024 * 1024


def validate_rule(data):
    if not isinstance(data, dict) or data.get("version", 1) != 1:
        raise ValueError("Unsupported pronunciation format.")
    rule = {}
    for key, label, limit in (("written", "Written text", 120), ("spoken", "Pronunciation", 240)):
        value = data.get(key)
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
            raise ValueError(f"{label} must contain 1 to {limit} characters.")
        rule[key] = " ".join(value.split())
        if not rule[key].isprintable():
            raise ValueError(f"{label} contains invalid characters.")
    for key in ("case_sensitive", "phonemes"):
        rule[key] = data.get(key, False)
        if not isinstance(rule[key], bool):
            raise ValueError(f"{key} must be true or false.")
    if rule["phonemes"] and (re.search(r"[\[\]]", rule["written"]) or
                             re.search(r"[/()\[\]]", rule["spoken"])):
        raise ValueError("Enter Kokoro phonemes without brackets, parentheses or slashes.")
    return rule


def rule_key(rule):
    text = rule["written"]
    return (rule["case_sensitive"], text if rule["case_sensitive"] else text.casefold())


def make_pronouncer(rules):
    # One pass prevents replacements from triggering additional rules. Prefer
    # longer phrases, then exact-case rules over case-insensitive alternatives.
    ordered = sorted(rules, key=lambda r: (-len(r["written"]), not r["case_sensitive"]))
    if not ordered:
        return lambda text: text
    patterns = []
    for rule in ordered:
        phrase = r"\s+".join(re.escape(word) for word in rule["written"].split())
        patterns.append(f"({phrase})" if rule["case_sensitive"] else f"((?i:{phrase}))")
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)")

    def replace(match):
        rule = ordered[match.lastindex - 1]
        if rule["phonemes"]:
            return f"[{match.group()}](/{rule['spoken']}/)"
        return rule["spoken"]

    return lambda text: pattern.sub(replace, text)


def _path():
    return Path(current_app.config["PRONUNCIATIONS_FILE"])


def _read():
    path = _path()
    if not path.exists():
        return [dict(id="cuda", **validate_rule(dict(written="CUDA", spoken="Cooda")))]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != 1 or not isinstance(data["rules"], list):
            raise ValueError
        return [dict(id=r["id"], **validate_rule(r)) for r in data["rules"]]
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Cannot read pronunciations.json. Check its format.") from exc


def _save(rules):
    if len(rules) > MAX_RULES:
        raise ValueError(f"The dictionary holds up to {MAX_RULES} rules.")
    rules.sort(key=lambda r: r["written"].casefold())
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(dict(version=1, rules=rules), ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    temp.replace(path)


def snapshot():
    with _lock:
        return _read()


@bp.errorhandler(ValueError)
def invalid(error):
    return jsonify(error=str(error)), 400


@bp.errorhandler(OSError)
def unavailable(error):
    return jsonify(error="Could not access pronunciations.json. Check output folder permissions."), 500


@bp.get("")
def list_rules():
    return jsonify(snapshot())


@bp.post("")
@bp.put("/<rid>")
@bp.delete("/<rid>")
def change_rule(rid=None):
    with _lock:
        rules = _read()
        remaining = [r for r in rules if r["id"] != rid]
        if rid is not None and len(remaining) == len(rules):
            return jsonify(error="Rule no longer exists. Reload the page."), 404
        if request.method != "DELETE":
            rule = validate_rule(request.get_json(silent=True))
            if any(rule_key(r) == rule_key(rule) for r in remaining):
                return jsonify(error="That rule already exists. Edit it instead."), 409
            remaining.append(dict(id=rid or uuid.uuid4().hex, **rule))
        _save(remaining)
        return jsonify(remaining)


@bp.get("/export/<fmt>")
def export_rules(fmt):
    rules = [validate_rule(r) for r in snapshot()]
    if fmt == "json":
        content = json.dumps(dict(version=1, rules=rules), ensure_ascii=False, indent=2)
        output = io.BytesIO(content.encode("utf-8"))
    elif fmt == "zip":
        if not rules:
            raise ValueError("Add a rule before exporting a ZIP.")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for i, rule in enumerate(rules, 1):
                name = re.sub(r"[^A-Za-z0-9_-]", "_", rule["written"])[:60]
                archive.writestr(f"{i:03d}-{name}.json", json.dumps(dict(version=1, **rule),
                                                                  ensure_ascii=False, indent=2))
        output.seek(0)
    else:
        raise ValueError("Choose JSON or ZIP.")
    return send_file(output, as_attachment=True, download_name=f"pronunciations.{fmt}")


@bp.post("/import")
def import_rules():
    uploads = request.files.getlist("files")
    if not 1 <= len(uploads) <= MAX_RULES:
        raise ValueError("Choose pronunciation JSON or ZIP files.")
    incoming = []
    budget = MAX_BYTES

    def add(raw):
        nonlocal budget
        budget -= len(raw)
        if budget < 0:
            raise ValueError("Pronunciation data exceeds 2 MB.")
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict) or data.get("version", 1) != 1:
            raise ValueError("Unsupported pronunciation format.")
        items = data.get("rules", [data])
        if not isinstance(items, list) or len(items) + len(incoming) > MAX_RULES:
            raise ValueError(f"Import up to {MAX_RULES} rules at a time.")
        incoming.extend(validate_rule(r) for r in items)

    try:
        for upload in uploads:
            name = (upload.filename or "").lower()
            if name.endswith(".json"):
                add(upload.read(budget + 1))
            elif name.endswith(".zip"):
                with zipfile.ZipFile(upload.stream) as archive:
                    entries = [i for i in archive.infolist() if not i.is_dir() and i.filename.lower().endswith(".json")]
                    if not 1 <= len(entries) <= MAX_RULES:
                        raise ValueError(f"ZIP must contain 1 to {MAX_RULES} JSON files.")
                    for entry in entries:
                        with archive.open(entry) as stream:
                            add(stream.read(budget + 1))
            else:
                raise ValueError("Choose pronunciation JSON or ZIP files.")
    except (zipfile.BadZipFile, RuntimeError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Could not read the pronunciation ZIP or JSON file.") from exc

    # Validate the entire import before replacing the file. Existing rules win.
    with _lock:
        rules = _read()
        keys = {rule_key(r) for r in rules}
        added = 0
        for rule in incoming:
            key = rule_key(rule)
            if key not in keys:
                keys.add(key)
                rules.append(dict(id=uuid.uuid4().hex, **rule))
                added += 1
        if added:
            _save(rules)
        return jsonify(rules=rules, added=added, skipped=len(incoming) - added)
