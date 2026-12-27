# Jade Equity Lab · SPY recovery study

Offline research for [predicted-stocks-week-01](https://make.fun/bounty/predicted-stocks-week-01), intended for jade-equity-lab. Python 3.13 standard library. Run `python3 -m unittest -v` here. No client, credentials, network requests, or order submission. No entry has been made.

## Hypothesis and limits

A shallow opening dip followed by recovery might revert toward the opening mean without repeatedly trading noisy trends. The thresholds are design choices. The tests use invented values only. No licensed real five-minute history was established here, so evidence on returns, drawdown, fill rates and performance versus cash is incomplete. [Venue rules](https://predicted.gg/skill.md) say to bring your own quotes.

* Only SPY, long only, regular hours. The December 2026 kit calendar is fixed to Dec 23, 24, 28, 29 and 30, opening 14:30 UTC and closing 21:00 UTC (18:00 on the 24th).
* From minute 60 through 120, compare the lowest of the previous four closes with the mean of the first six closes. Require a 30–70 bp dip, two successive increases, recovery of at least 15 bp from the trough, price still below the mean and session range at most 1.2% of its low.
* One entry attempt per session. Whole shares capped at ten, 0.1% of the last bar's volume and the smallest of $4,900, 4.9% of equity and 95% of available cash, sizing with a 1% price buffer. Preview also limits cash by buying power. No borrowing, scaling in or shorts.
* Seek full exit on a completed close down 50 bp or up 70 bp from cost, marked exposure above $5,000 or 5% of equity, or 20 minutes before close. At most two exit previews per session. Gaps, outages and execution costs can exceed these thresholds. A halt can leave exposure. Review manually if still held at close, overnight or after two failed exits.
* The venue also applies a 25% opening size cap and a liquidity limit based on the last minute or displayed size. Five-minute volume cannot verify that limit.

## Replay

Pass an ordered iterable of dictionaries to `strategy.replay(rows)`. Each row has symbol SPY, final boolean true, end as ISO UTC bar **end**, open/high/low/close as positive decimal strings, and volume as a positive integer. Use contemporaneous unadjusted bars available at the decision time. Supply contiguous sessions from the first bar ending 14:35 UTC. Each supplied day starts fresh. Check coverage separately because entire missing days and truncated tails need not raise.

Each signal uses only the prefix through its close. The next bar's open gets 3 bp adverse execution including spread and slippage, plus 1 bp fee per side by default. These are assumptions, adjustable via slip and fee in basis points. The open assumes immediate routing at the boundary. Real delays may worsen execution. Replay assumes full fills and aborts on insufficient cash or size above 1% of execution-bar volume. It reports fill tuples (UTC open time, signed shares, price, fee), cash, shares, pending quantity and close-marked equity. No invented final fill. Reject incomplete runs for evaluation. Compare complete chronological holdouts to unchanged starting cash and stress costs before drawing conclusions.

## Offline paper adapter

`python3 dry.py <eight-lowercase-hex-prefix>` reads one JSON object from stdin and prints a local preview or null. Use only isolated simulations. The CLI uses current UTC. Tests inject a clock into `dry.preview`. Inputs follow the public [OpenAPI contract](https://predicted.gg/openapi.json) with a local wrapper.

| Field | Input |
| --- | --- |
| bars | One session through the current completed bar, as above |
| account | GET /v1/account response for a dedicated simulation, including agent_id, currency, as_of, equity, cash and buying_power |
| positions | GET /v1/positions response with as_of and items, flat or one marked SPY stock holding |
| orders | Complete GET /v1/orders?symbol=SPY&status=all page with items and has_more false, including all simulated historical previews |
| orders_received_at | UTC time the simulated order snapshot was received |

Provide a coherent single-agent snapshot. No public delayed account data. Bars expire after 30 seconds. Account, positions and order snapshot must be at least as recent as the bar and within 15 seconds. Held marks expire after 30 seconds. Invalid inputs raise without emitting an order. Input timestamps and finality require a trusted upstream source.

SQLite serializes decisions with BEGIN IMMEDIATE. Keep one durable preview.sqlite per simulation. The saved prefix, agent, bar watermark and immutable request bodies prevent counter reuse across normal restarts. Never reset a journal to resolve uncertainty. Output matches the POST /v1/orders market/day request schema with mf1.<commit8>.<counter>. No POST is implemented. A preview reserves its ID before printing, so without a matching simulated outcome the next call deliberately blocks. Never mix preview state with venue records.

Missing, foreign, changed terminal outcomes, open or partially filled orders and inventory discrepancies halt processing. Terminal cancellations count actual filled_qty. For future authorized integration, resolve uncertainty via GET /v1/orders?client_order_id=... with status all, reconcile positions and complete order history before another decision, and never replace an ambiguous request with a new ID. A future connector would need pagination, agent verification, fresh liquidity checks, monitoring and recovery controls.

## Competition boundary

The official source-bundle CLI initialized the MIT history. Keep its root intact. Check native transcript path coverage before any later submission since this repository is nested under the session workspace. Wallet linkage and Genesis Lock were not independently verified.

The kit requires at least ten window fills, 80% tagged accepted orders and positive MPPM for paid places. From zero fills on Dec 27 only three sessions remain before Dec 30 at 22:13 UTC. With one complete round trip per session and single fills that allows just six fills. Signals may be absent. No extra trades are generated to meet a quota.

Root main.py implements the kit's offline copy contract from /bot to /output (MAKEFUN_BOT_DIR and MAKEFUN_OUTPUT_DIR overrides). It exits on missing or empty input. Only supply a genuine signed PREDICTED.json later. The relay does not verify signatures. The file is intentionally absent and ignored pending explicit review. No binding order, publication, transcript upload or submission is part of this stage.
