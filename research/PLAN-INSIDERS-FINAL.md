# "3 or more insiders bought", final check from 2023: fixed before the result was seen (23/12/2026)

**Status before this check:** this setup (I1, exit H) did NOT pass the first stage (2016-2022: 846 trades, +7.69% against +6.73% for S&P 500, p = 0.27, ahead in 3 of 7 years). It is checked on 2023+ because it was the most promising of 12, so a good result would be a reason to follow it live, not proof.

**The rule, unchanged from PLAN-EVENTS.md:** at least 3 different officers or directors bought on the open market within 30 days; buy at the next open; up to 6 new stocks a day, biggest total first; fixed stop 5 ATR below the entry; sell after 120 trading days at the latest; cost 0.2% or 0.4%.

**Period:** signals from 01/01/2023 whose longest possible trade ends by 21/12/2026 (the end of the price file). It is opened once, for this setup only.

**Passes only if all hold. On its own:**
1. at least 200 trades
2. average result above zero after costs, p < 0.05 (bootstrap over whole quarters)
3. average result above zero in at least 3 of the 4 calendar years

**Against simply holding:**
4. above S&P 500 over the same days, p < 0.05
5. above the average tradable stock over the same days
6. still above S&P 500 with double cost
7. still above S&P 500 with only stocks that trade $10M+ a day

**Also reported, not a pass mark:** the same stocks bought with the same stop and the same maximum holding time on ordinary days (every 5th trading day of the period), to see whether the insider buying itself adds anything for that stock.
