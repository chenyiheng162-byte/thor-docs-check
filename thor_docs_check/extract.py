"""Find live API examples, and the response printed next to them, in Markdown."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

API_HOSTS = re.compile(
    r"https://(?:gateway\.liquify\.com/chain/thorchain_(?:v1_)?(?:api|midgard|rpc)"
    r"|(?:thornode|midgard|rpc)\.(?:thorchain\.network|ninerealms\.com|thorchain\.org))"
)
URL = re.compile(API_HOSTS.pattern + r"[^\s`\"'\]|\u200b]*")
FENCE = re.compile(r"^\s*(```+|~~~+)(.*)$")
INLINE_JSON = re.compile(r"^`(\{.*\})`\s*$")
HEADING = re.compile(r"^#{1,6}\s+(.*)$")
ELLIPSIS = ("...", "\u2026")
PLACEHOLDER = re.compile(r"[<>{}$]|\.\.\.")


@dataclass
class Example:
    file: str
    line: int
    url: str
    heading: str = ""
    response: object = None          # parsed JSON shown in the docs, if any
    response_line: int = 0
    partial: bool = False            # the docs cut the example short with "..."


def clean_url(raw):
    """Undo Markdown escapes and drop the closing punctuation of a link."""
    url = raw.replace("\\&", "&").replace("\\_", "_").replace("&amp;", "&")
    depth = 0
    for index, char in enumerate(url):
        depth += {"(": 1, ")": -1}.get(char, 0)
        if depth < 0:  # the ")" that closes the Markdown link
            url = url[:index]
            break
    url = url.rstrip(".,;:*\\")
    return url


def parse_json_lenient(text):
    """Docs examples are sometimes cut short: allow '...' lines and a missing brace."""
    body = "\n".join(l for l in text.splitlines() if l.strip() not in ELLIPSIS)
    body = re.sub(r",(\s*[}\]])", r"\1", body).strip()
    for candidate in (body, body.rstrip(",") + "\n}"):
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    return None


def extract(path, root=None):
    path = Path(path)
    name = str(path.relative_to(root)) if root else str(path)
    examples, heading, fence, block, block_start = [], "", None, [], 0
    pending = None  # latest example in this section that has no response yet
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        mark = FENCE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
                parsed = parse_json_lenient("\n".join(block))
                if pending and pending.response is None and isinstance(parsed, (dict, list)):
                    pending.response, pending.response_line = parsed, block_start
                    pending.partial = any(l.strip() in ELLIPSIS for l in block)
                fence = None
                continue
            block.append(line)
        elif mark:
            fence, block, block_start = mark.group(1), [], number
            continue
        elif HEADING.match(line):
            heading, pending = HEADING.match(line).group(1), None
        else:
            inline = INLINE_JSON.match(line.strip())
            if inline and pending and pending.response is None:
                pending.response = parse_json_lenient(inline.group(1))
                pending.response_line = number
        if fence and "curl" not in line:
            continue  # URLs split over several lines inside a fence are not runnable
        for match in URL.finditer(line):
            url = clean_url(match.group(0))
            if PLACEHOLDER.search(url):
                continue
            if examples and examples[-1].url == url and examples[-1].heading == heading:
                continue
            pending = Example(name, number, url, heading)
            examples.append(pending)
    return examples


def extract_tree(root, skip=("archived", "architecture", "superpowers")):
    root = Path(root)
    found = []
    for path in sorted(root.rglob("*.md")):
        if any(part in skip for part in path.relative_to(root).parts):
            continue
        found.extend(extract(path, root))
    return found
