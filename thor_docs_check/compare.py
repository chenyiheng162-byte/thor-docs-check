"""Compare a response printed in the docs with the one the API returns today."""
import re

NUMBER = re.compile(r"\d+")
TRACE = re.compile(r"\s*\[[^\[\]]*\.go:\d+\]")


def shape(value, prefix=""):
    """Set of key paths. List items are merged, because their order carries no schema."""
    keys = set()
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix}.{key}" if prefix else key
            keys.add(path)
            keys |= shape(child, path)
    elif isinstance(value, list):
        for child in value:
            keys |= shape(child, prefix + "[]")
    return keys


def top_missing(paths):
    """Keep a missing parent, drop its children."""
    return sorted(p for p in paths if not any(p.startswith(q + ".") or p.startswith(q + "[]") for q in paths if q != p))


def is_error(value):
    return isinstance(value, dict) and "message" in value and ("code" in value or "error" in value)


def normalise_error(text):
    """Amounts and source positions change from call to call, wording should not."""
    return NUMBER.sub("N", TRACE.sub("", text)).strip()


def compare(documented, live, partial=False):
    """Return a list of (kind, detail)."""
    if is_error(documented):
        if not is_error(live):
            return [("error-example-now-succeeds", f"docs show: {documented['message']}")]
        old, new = normalise_error(documented["message"]), normalise_error(live["message"])
        problems = []
        if old != new:
            problems.append(("error-text-changed", f"docs: {documented['message']} | live: {live['message']}"))
        if documented.get("code") != live.get("code"):
            problems.append(("error-code-changed", f"docs: {documented.get('code')} | live: {live.get('code')}"))
        return problems
    if is_error(live):
        return [("example-now-fails", str(live["message"]))]
    if isinstance(documented, dict) and isinstance(live, list) and all(isinstance(i, dict) for i in live):
        # docs often print one element of an array; compare it with the union of all elements
        merged = {}
        for item in live:
            merged.update(item)
        live, partial = merged, True
    if type(documented) is not type(live):
        return [("type-changed", f"docs: {type(documented).__name__} | live: {type(live).__name__}")]
    before, now = shape(documented), shape(live)
    problems = []
    gone = top_missing(before - now)
    if gone:
        problems.append(("fields-not-returned", ", ".join(gone)))
    if isinstance(documented, dict) and before and not partial:
        # only top level: nested additions are mostly optional fields
        added = sorted(k for k in now - before if "." not in k and "[]" not in k)
        if added:
            problems.append(("fields-not-documented", ", ".join(added)))
    return problems
