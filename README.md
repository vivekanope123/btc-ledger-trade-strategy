# btc-ledger-trade-strategy

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/vivekanope123/btc-ledger-trade-strategy/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/vivekanope123/btc-ledger-trade-strategy/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A diversified basket + circuit breaker for the BTC Ledger bounty: it trades
ETH, SOL and RAY against BTC on 15-minute candles, starting from 1 BTC of paper
money, and is scored on final BTC × (1 − worst drawdown).

## How it decides

- **Enter at once, fully invested, equal-weight:** ETH 34%, SOL 33%, RAY 33%
  of total holdings, each asset bought on its first line (within the first 24
  steps, so a missing early candle just delays that asset's buy).
- **Hold.** No rotation, no momentum exits — 15-minute returns are
  mean-reverting and every round trip costs 0.6% in fees, so active trading
  tested worse than holding on the practice window and on bootstrapped windows.
- **One circuit breaker:** holdings 4% below their peak → liquidate everything
  and never re-enter. The score is final BTC × (1 − worst drawdown), so
  capping the drawdown is worth more than the last few percent of a fall.
- **Exact ledger mirror:** the bot tracks its own BTC balance, quantities,
  pending fills and latest closes with exact integers, following the replay's
  rules (fills at the next candle's open, 0.3% fee). See `STRATEGY.md` for the
  full reasoning and validation numbers.

Practice window (exact replay, confirmed by grade-local): final BTC **1.0817**,
score **1.0552**, worst drawdown 2.45%, 3 trades. The practice leaderboard is
dominated by hindsight DP schedules fitted to the practice candles (top entries
at 1.4371, 99.8% of the perfect-foresight optimum); this bot is built for the
unseen final window instead — adaptive, and validated on 60 block-bootstrapped
windows per regime (zero-drift mean 0.963, as-recorded 1.053, bull 1.242), beating
the previous trend-holder entry in every regime.

## Run it

```sh
python3 main.py < candles.jsonl
```

One JSON candle per line on stdin (`{"asset":"ETH","t":...,"open":"...",
"high":"...","low":"...","close":"...","volume":"0"}`), one JSON decision
per line on stdout (`{"action":"hold"}` or `{"action":"buy","pct":N}` /
`{"action":"sell","pct":N}`). Standard library only, Python 3.13,
deterministic: the same candles always give the same decisions.

---

<sub>Entered on [make.fun](https://make.fun/?ref=9mfqd80q&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
