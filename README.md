# thor-docs-check

Reads the THORChain documentation, runs every THORNode and Midgard example in it against the live API,
and reports where the two no longer agree.

It needs Python 3.9 or later and nothing else.

```bash
git clone --depth 1 https://github.com/thorchain/docs
python -m thor_docs_check docs
```

## What it checks

| Check | Reported as |
| --- | --- |
| The link answers | `http-error` |
| The host still has a DNS record | `host-has-no-address` |
| Fields in the example response still exist | `fields-not-returned`, `type-changed` |
| The example error is still the error you get (amounts are ignored) | `error-text-changed`, `error-code-changed`, `error-example-now-succeeds` |
| A documented success still succeeds | `example-now-fails` |
| The dust threshold table matches `/thorchain/inbound_addresses` | `dust-threshold-differs`, `dust-threshold-missing` |
| The API returns top-level fields the example lacks | `fields-not-documented` (note) |
| The request failed but the host exists, so it may be your network | `unreachable` (note) |

The exit code is 1 if there is a problem, 0 if there are only notes. `--json` gives machine-readable output.

It sends about one request every 1.1 seconds, asks for each URL once, and only makes GET requests.
`--record FILE` saves the replies and `--replay FILE` runs without a network.
Pages under `archived`, `architecture` and `superpowers` are skipped.

## First run, 24 December 2026 (UTC)

| Docs | Links | Problems | After the proposed patch |
| --- | --- | --- | --- |
| Developer docs, `thorchain/thornode` at `e0b993c` | 89 | 24 | 6 |
| User docs, `thorchain/docs` at `c2767de` | 37 | 5 | 1 |

What integrators would notice first:

- **Dust thresholds.** The table says 1 gwei for ETH, BASE, AVAX and BSC, 1 uatom for GAIA and 10,000 sats for LTC.
  The API and `common/chain.go` say 10,000 gwei (ETH, BASE), 1,000,000 gwei (AVAX), 100,000 gwei (BSC), 10,000 uatom
  and 100,000 sats. The same page says that smaller transfers are silently ignored.
- **Endpoints.** `thornode`, `midgard` and `rpc` under `thorchain.network` have no DNS record.
  `grpc.thorchain.network` has none either (checked by hand, the tool does not read bare host names).
- **Quote response.** The quickstart shows `slippage_bps`, `streaming_slippage_bps` and `expected_amount_out_streaming`
  at the top level. The API no longer returns them; `fees.slippage_bps` is still there.
- **Oracle.** `/oracle/prices` and `/oracle/price/{symbol}` wrap their data in `prices` and `price`.

What is left needs a maintainer's decision: four examples point at blocks or transactions the public endpoint no longer has,
one pool was removed with BNB Beacon Chain, one THORName example has expired, and one link opens an API base path that has no page.

## Limits

- Comparison is by field name and error wording. A wrong explanation around a correct example is not found.
- Requests split over several lines, and URLs with placeholders, are skipped.
- The dust check expects the current table header.
- One provider (Liquify) is behind most links, so a finding describes that endpoint, not every node.

## Tests

```bash
python -m unittest tests.test_check
```

18 offline tests. CI runs them on every push. A weekly job runs the live check and puts the table in the job summary.

Written with AI assistance (Claude). Not affiliated with THORChain. MIT license.
