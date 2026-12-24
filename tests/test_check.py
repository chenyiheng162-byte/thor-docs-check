import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from thor_docs_check import cli, compare, dust, extract, fetch

API = "https://gateway.liquify.com/chain/thorchain_api"


class Client:
    def __init__(self, **replies):
        self.replies, self.asked = replies.pop("replies", {}), []

    def get(self, url):
        self.asked.append(url)
        status, body = self.replies.get(url, (0, ""))
        return {"status": status, "body": body if isinstance(body, str) else json.dumps(body), "error": "refused"}


def docs(text, name="page.md"):
    folder = Path(tempfile.mkdtemp())
    (folder / name).write_text(text, encoding="utf-8")
    return folder


class Extract(unittest.TestCase):
    def one(self, text):
        return extract.extract(docs(text) / "page.md")

    def test_markdown_link_escapes_and_text_after_it(self):
        found = self.one(f"[x]({API}/thorchain/quote/swap?a=1\\&b=2)shows more")
        self.assertEqual([e.url for e in found], [f"{API}/thorchain/quote/swap?a=1&b=2"])

    def test_zero_width_space_is_not_part_of_a_url(self):
        self.assertEqual(self.one(f"\u200b[{API}/a]({API}/a)\u200b")[0].url, f"{API}/a")

    def test_curl_in_a_fence_counts_and_split_urls_do_not(self):
        self.assertEqual(len(self.one(f"```bash\ncurl {API}/a\n```")), 1)
        self.assertEqual(self.one(f"```json\n{API}/a \\\nfrom=1\n```"), [])

    def test_response_belongs_to_the_url_above_it_in_the_same_section(self):
        found = self.one(f'{API}/a\n```json\n{{"x": 1}}\n```\n# Next\n```json\n{{"y": 1}}\n```\n{API}/b')
        self.assertEqual([e.response for e in found], [{"x": 1}, None])

    def test_unclosed_and_shortened_examples_still_parse(self):
        self.assertEqual(self.one(f'{API}/a\n```json\n{{\n"x": 1\n```')[0].response, {"x": 1})
        short = self.one(f'{API}/a\n```json\n{{\n...\n"x": 1,\n...\n}}\n```')[0]
        self.assertEqual((short.response, short.partial), ({"x": 1}, True))

    def test_inline_error_response(self):
        self.assertEqual(self.one(f'{API}/a\n`{{"code":3,"message":"m"}}`')[0].response["code"], 3)

    def test_placeholder_urls_are_skipped(self):
        self.assertEqual(self.one(f"{API}/thorchain/quote?to=<20bf>"), [])

    def test_archived_pages_are_skipped(self):
        root = docs("nothing")
        (root / "archived").mkdir()
        (root / "archived" / "old.md").write_text(f"{API}/a")
        self.assertEqual(extract.extract_tree(root), [])


class Compare(unittest.TestCase):
    def kinds(self, *args, **kw):
        return [k for k, _ in compare.compare(*args, **kw)]

    def test_values_may_differ_but_fields_may_not(self):
        self.assertEqual(self.kinds({"a": 1}, {"a": 2}), [])
        self.assertEqual(compare.compare({"a": 1, "b": {"c": 1}}, {"a": 1}), [("fields-not-returned", "b")])

    def test_new_fields(self):
        self.assertEqual(self.kinds({"a": 1}, {"a": 1, "z": 1}), ["fields-not-documented"])
        self.assertEqual(self.kinds({"a": 1}, {"a": 1, "z": 1}, partial=True), [])

    def test_one_element_shown_for_an_array(self):
        self.assertEqual(self.kinds({"chain": "BTC"}, [{"chain": "ETH", "router": "0x"}]), [])
        self.assertEqual(self.kinds({"gone": 1}, [{"chain": "ETH"}]), ["fields-not-returned"])

    def test_array_wrapped_in_an_object(self):
        self.assertEqual(self.kinds([{"symbol": "BTC"}], {"prices": []}), ["type-changed"])

    def test_errors_ignore_amounts_and_source_positions(self):
        old = {"code": 3, "message": "emit 26 less than 27: bad [a/b@v1.0.2/errors.go:151]: invalid"}
        new = {"code": 3, "message": "emit 9 less than 11: bad [FkAtg_/errors.go:9]: invalid"}
        self.assertEqual(self.kinds(old, new), [])
        self.assertEqual(self.kinds(old, dict(new, code=2)), ["error-code-changed"])
        self.assertEqual(self.kinds(old, {"code": 3, "message": "other"}), ["error-text-changed"])
        self.assertEqual(self.kinds(old, {"memo": "="}), ["error-example-now-succeeds"])
        self.assertEqual(self.kinds({"memo": "="}, new), ["example-now-fails"])


TABLE = "| Chain | Threshold (base units) |\n| --- | --- |\n| ETH | 1 gwei |\n| SOL | 1,000,000 lamports (0.001 SOL) |\n"


class Dust(unittest.TestCase):
    def test_units_are_converted_to_1e8(self):
        rows = dust.read_table(docs(TABLE) / "page.md")
        found = dust.check(rows, [{"chain": "ETH", "dust_threshold": "1000"}, {"chain": "SOL", "dust_threshold": "100000"},
                                  {"chain": "ZEC", "dust_threshold": "15000"}])
        self.assertEqual([(k, d.split(":")[0]) for _, k, d in found],
                         [("dust-threshold-differs", "ETH"), ("dust-threshold-missing", "ZEC")])


class Cli(unittest.TestCase):
    DNS = "https://dns.google/resolve?name=thornode.thorchain.network&type=A"
    PAGE = "https://thornode.thorchain.network/thorchain/doc"

    def test_missing_host_is_told_apart_from_a_local_network_problem(self):
        root = docs(self.PAGE)
        gone = cli.run(root, Client(replies={self.DNS: (200, {"Status": 3})}))[1]
        self.assertEqual(gone[0]["kind"], "host-has-no-address")
        for reply in ((200, {"Status": 0, "Answer": [1]}), (0, "")):
            self.assertEqual(cli.run(root, Client(replies={self.DNS: reply}))[1][0]["kind"], "unreachable")

    def test_a_trading_halt_is_not_a_docs_problem(self):
        halted = {"code": 3, "message": "failed to simulate swap: trading is halted, can't process swap: invalid request"}
        for shown in ('{"memo": "="}', '{"code": 3, "message": "amount less than min swap amount"}'):
            found = cli.run(docs(f"{API}/q\n```json\n{shown}\n```"), Client(replies={f"{API}/q": (400, halted)}))[1]
            self.assertEqual([f["kind"] for f in found], ["trading-halted"])
        self.assertIn("trading-halted", cli.INFO)
        same = docs(f"{API}/q\n```json\n{json.dumps(halted)}\n```")
        self.assertEqual(cli.run(same, Client(replies={f"{API}/q": (400, halted)}))[1], [])

    def test_http_error_and_report_position(self):
        found = cli.run(docs(f"\n\n{API}/a"), Client(replies={f"{API}/a": (404, "Not Found")}))[1]
        self.assertEqual((found[0]["line"], found[0]["kind"]), (3, "http-error"))

    def test_exit_codes_with_a_recording(self):
        root = docs(f'{API}/a\n```json\n{{"x": 1}}\n```')
        recording = root / "r.json"
        for body, code in (('{"x": 2}', 0), ('{"y": 2}', 1), ('{"x": 1, "y": 2}', 0)):
            recording.write_text(json.dumps({f"{API}/a": {"status": 200, "body": body}}))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main([str(root), "--replay", str(recording)]), code)

    def test_baseline_hides_known_problems_only(self):
        root = docs(f"{API}/a\n\n{API}/b")
        recording, base = root / "r.json", root / "base.json"

        def call(a, b, *flags):
            recording.write_text(json.dumps({f"{API}/a": {"status": a, "body": f"height {a}"},
                                             f"{API}/b": {"status": b, "body": "x"}}))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                return cli.main([str(root), "--replay", str(recording), *flags]), out.getvalue()

        self.assertEqual(call(500, 200, "--write-baseline", str(base))[0], 0)
        self.assertEqual(len(json.loads(base.read_text())), 1)
        self.assertEqual(call(500, 200)[0], 1)
        self.assertEqual(call(501, 200, "--baseline", str(base))[0], 0)  # same problem, other reply text
        code, out = call(500, 404, "--baseline", str(base))
        self.assertEqual((code, "| page.md:3 |" in out, "| page.md:1 |" in out), (1, True, False))
        self.assertIn("1 baseline entries no longer occur", call(200, 200, "--baseline", str(base))[1])

    def test_baseline_keeps_chains_apart(self):
        rows = [{"file": "p", "line": 1, "kind": "dust-threshold-differs", "detail": f"{c}: docs", "url": "u"}
                for c in ("ETH", "BSC")]
        fresh, known, gone = cli.split_known(rows, [list(cli.key(rows[0]))])
        self.assertEqual((fresh, known, gone), ([rows[1]], 1, 0))

    def test_an_unchecked_link_does_not_make_its_baseline_entry_obsolete(self):
        note = {"file": "p", "line": 1, "kind": "trading-halted", "detail": "", "url": "u"}
        self.assertEqual(cli.split_known([note], [["p", "fields-not-returned", "u", ""]]), ([note], 0, 0))

    def test_replay_never_uses_the_network(self):
        path = docs("") / "r.json"
        path.write_text("{}")
        self.assertEqual(fetch.Replay(path).get(f"{API}/a")["error"], "not in recording")


if __name__ == "__main__":
    unittest.main()
