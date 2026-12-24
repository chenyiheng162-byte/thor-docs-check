"""python -m thor_docs_check DOCS_DIR"""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__, compare, dust, extract, fetch

API = "https://gateway.liquify.com/chain/thorchain_api"
# These depend on what one THORName or pool holds today, or are additions. Reported, but not fatal.
INFO = {"fields-not-documented", "unreachable", "trading-halted"}
HALTED = "trading is halted"


def host_is_gone(client, host):
    """A failed request may be our own network. Ask a public resolver whether the name exists."""
    reply = fetch.as_json(client.get(f"https://dns.google/resolve?name={host}&type=A"))
    if not reply:
        return None
    return reply.get("Status") == 3 or (reply.get("Status") == 0 and not reply.get("Answer"))


def check_example(client, example):
    reply = client.get(example.url)
    if reply["status"] == 0:
        host = urlsplit(example.url).hostname
        if host_is_gone(client, host):
            return [("host-has-no-address", host)]
        return [("unreachable", f"{host}: {reply.get('error', '')}")]
    live = fetch.as_json(reply)
    if compare.is_error(live) and HALTED in str(live["message"]) and HALTED not in json.dumps(example.response):
        # quotes fail for everyone during a halt; that says nothing about the docs
        return [("trading-halted", "not checked, the API refuses quotes right now")]
    if example.response is not None and live is not None:
        return compare.compare(example.response, live, example.partial)
    if reply["status"] >= 400:
        return [("http-error", f"{reply['status']} {reply['body'].strip()[:160]}")]
    return []


def run(root, client, skip=("archived", "architecture", "superpowers")):
    root, findings = Path(root), []
    examples = extract.extract_tree(root, skip)
    for example in examples:
        for kind, detail in check_example(client, example):
            findings.append({"file": example.file, "line": example.line, "kind": kind, "detail": detail, "url": example.url})
    for path in sorted(root.rglob("*.md")):
        if any(part in skip for part in path.relative_to(root).parts):
            continue
        rows = dust.read_table(path)
        if rows:
            url = f"{API}/thorchain/inbound_addresses"
            inbound = fetch.as_json(client.get(url))
            for line, kind, detail in dust.check(rows, inbound) if isinstance(inbound, list) else []:
                findings.append({"file": str(path.relative_to(root)), "line": line, "kind": kind, "detail": detail, "url": url})
    return examples, findings


def key(finding):
    """Identifies a finding across runs: line numbers, block heights and reply text move, these do not."""
    chain = finding["detail"].split(":")[0] if finding["kind"].startswith("dust-") else ""
    return (finding["file"], finding["kind"], finding["url"], chain)


def split_known(findings, baseline):
    """Return (new findings, how many are in the baseline, how many baseline entries no longer occur)."""
    known, seen = {tuple(k) for k in baseline}, {key(f) for f in findings}
    unchecked = {f["url"] for f in findings if f["kind"] in ("unreachable", "trading-halted")}
    fresh = [f for f in findings if key(f) not in known]
    return fresh, len(findings) - len(fresh), sum(k not in seen and k[2] not in unchecked for k in known)


def as_markdown(examples, findings):
    fatal = sum(f["kind"] not in INFO for f in findings)
    shown = sum(e.response is not None for e in examples)
    out = [f"Checked {len(examples)} API links, {shown} of them with an example response. "
           f"{fatal} problem(s), {len(findings) - fatal} note(s).", ""]
    if findings:
        out += ["| Where | Kind | Detail |", "| --- | --- | --- |"]
        for f in findings:
            detail = f["detail"].replace("|", "\\|").replace("\n", " ")
            out.append(f"| {f['file']}:{f['line']} | {f['kind']} | {detail} |")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="thor-docs-check", description="Compare THORChain docs with the live API.")
    parser.add_argument("docs", help="folder with Markdown files")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--record", metavar="FILE", help="save every reply, for --replay")
    parser.add_argument("--replay", metavar="FILE", help="answer from a recording, no network")
    parser.add_argument("--baseline", metavar="FILE", help="report only findings that are not listed in FILE")
    parser.add_argument("--write-baseline", metavar="FILE", help="list today's problems in FILE and exit 0")
    parser.add_argument("--delay", type=float, default=1.1, help="seconds between requests (default 1.1)")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    if not Path(args.docs).is_dir():
        parser.error(f"not a folder: {args.docs}")
    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8")) if args.baseline else None
    client = fetch.Replay(args.replay) if args.replay else fetch.Live(delay=args.delay)
    examples, findings = run(args.docs, client)
    if args.record:
        Path(args.record).write_text(json.dumps(client.cache, indent=1, sort_keys=True), encoding="utf-8")
    if args.write_baseline:
        # notes never fail a run, and "unreachable" may be our own network, so neither is accepted as known
        known = sorted({key(f) for f in findings if f["kind"] not in INFO})
        Path(args.write_baseline).write_text(json.dumps(known, indent=1) + "\n", encoding="utf-8")
        print(f"{len(known)} known problem(s) written to {args.write_baseline}")
        return 0
    if baseline is not None:
        findings, known, gone = split_known(findings, baseline)
    print(json.dumps(findings, indent=1) if args.json else as_markdown(examples, findings))
    if baseline is not None and not args.json:
        print(f"\nNot listed: {known} already in the baseline. {gone} baseline entries no longer occur and can be removed.")
    return 1 if any(f["kind"] not in INFO for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
