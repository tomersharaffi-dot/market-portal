# Setup test: plan fixed before any result was seen (23/12/2026)

**Question:** which setups, if any, made more money than S&P 500 over the same days, after costs?

**Data:** Yahoo daily open/high/low/close/volume, 2015 to 22/12/2026, for the portal's current stock list plus every ticker that was in the S&P 500 since 2015 (public membership list). Signals start in 2016.

**Tradable that day:** real price (before later splits) of at least $5, average daily trading of at least $10M over 50 days, a year of history.

**Trading rules for all tests:** signal at the close, buy at the next open. Up to 6 new stocks a day, strongest 12-month performers first. No second position in a stock already held. A gap through the stop is filled at the open. If stop and target are both touched on one day, the stop counts. Cost 0.2% per round trip.

**Setups (17 tests):**
- P1 portal: every stock with "כן" and "עכשיו". P2 portal: the daily list (quality and breakout groups). Both use the portal's own stop and target, up to 20 days. Fundamentals, analysts and earnings dates are not available for the past and are left neutral.
- S1 new 52-week high (first in 20 days) on 1.5x volume
- S2 momentum leader: strength 95+, price > MA50 > MA200
- S3 short dip in an uptrend: price > MA200, 2-day RSI < 10
- S4 bounce from a rising MA50: strength 70+, close above yesterday's high
- S5 breakout from a tight 25-day range after a 25% rise, on 1.5x volume
- S6 gap up of 5%+ on 3x volume that closes above its open
- S7 breakout and retest (the portal's pattern), closing up
- S1-S7 are each tested with exit A (stop 2 ATR, target 4 ATR, up to 20 days) and exit B (trailing stop 3 ATR below the highest close, up to 60 days). S3 also has exit C (sell at the close when it is above the 5-day average, up to 10 days).

**Stage 1, signals 2016-2022. A test passes only if all hold:**
1. at least 300 trades
2. average result above S&P 500 over the same days, p < 0.05 after Holm correction for all 17 tests (bootstrap over months)
3. average result above the average tradable stock over the same days, p < 0.05
4. ahead of S&P 500 in at least 5 of the 7 years

**Stage 2, signals from 2023, opened once and only for tests that passed stage 1:**
1. average result above zero, and above S&P 500 with p < 0.05 after Holm for the tests that got here
2. above the average tradable stock
3. still above S&P 500 with 0.4% cost
4. still above S&P 500 when only stocks that were S&P 500 members on that day are used

**Known gap:** companies that failed and left the market are mostly missing from Yahoo. This flatters every setup. Comparing with the average stock, and the members-only check, reduce it but do not remove it.
