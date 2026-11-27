*(Page 1)*

# Internship Work (3 Months): Project Summary

**Name:** Utkarsh Pandey  |  **Programme:** M.Tech  
**Roll No.:** ________________  |  **Guide:** ________________

## 1. Project Title

**Equal Earnings Are Not Equal Pay: Hours-Aware and Access-Aware Fairness for Driver Allocation in Ride-Hailing**

Base paper: Y. Kang et al., "Long-term Fairness in Ride-Hailing Platform", ECML PKDD 2024.

## 2. Project Description

In ride-hailing, the platform must decide which driver gets each ride request. My base paper does this with multi-objective multi-agent Q-learning (MOMAQL) and a demand forecaster, aiming for high total utility and equal total earnings. I worked on it in four stages.

### (a) Paper implementation

I started with the paper's own data, the NYC yellow taxi trips of March 2016, and kept 10,300,738 of the 12,210,952 trips after cleaning. From them I built 87 Manhattan nodes and distance, hour-wise travel-time and demand tables. The data has no driver ID, so I simulated 200 drivers: 76 full-time (avg. 46.4 h/week) and 124 part-time (avg. 14.0 h/week). Then I implemented the paper's method and its four baselines (Greedy, REASSIGN, LAF and Balance Ride-Pooling). I tested on full days of 25–31 March 2016 (5-minute slots), since the paper's 2-hour daily peak window caps a driver at 14 h/week and nobody can be full-time.

### (b) Gap finding

I found two gaps and measured them on the paper's data:

- **Gap 1a (time):** the utility uses only distance, and travel time is one average for the whole period. But the same trip takes 2.11× longer at peak (median), so the paper gets profit/loss wrong in 10.2% of cases.
- **Gap 1b (hours):** fairness is the variance of total earnings, so ₹6,000 in 60 h (₹100/h) and ₹6,000 in 15 h (₹400/h) count as perfectly fair. On my fleet, equal totals hid a 7.8× hourly-rate gap.
- **Gap 2 (access):** the paper never checks whether a driver who is online actually gets work.

---

*(Page 2)*

### (c) Gap implementation

For Gap 1a, I made the utility time-aware:

**U = Geo(s,d) ÷ c(s,d) − Geo(g,s) × c(g,s)**

Here c = travel time at that hour ÷ average travel time (s = pickup, d = drop, g = driver), so at c = 1 it is exactly the paper's utility. I also made a driver stay busy until the trip ends, as the paper lets one driver take many requests at once. For Gap 1b and Gap 2, I added two measures:

- **Hourly rate** ρ = earnings ÷ hours online, with its variance split into within-group and between-group (full-time vs part-time) parts by the law of total variance.
- **Utilisation** ν = busy time ÷ online time, and its variance.

All terms go into one objective. The RL state also sees the fairness deficits, and I calibrated the weights from a measured run because the paper's ω = 0.6 did not transfer.

### (d) Gap comparison

I compared my method with the reproduced paper method on the same drivers and requests:

- Part-time/full-time hourly-rate ratio: 1.62 → 0.97 (1.00 = equal). All five earlier methods gave 1.62 to 1.91.
- Between-group rate variance: 0.247 → 0.001 (−99.6%).
- Utilisation variance: 0.0129 → 0.0081 (−37.7%), and drivers idle all week: 1 → 0.
- Total utility fell only 0.7% (10,221 → 10,145).

I also found that switching on the paper's own fairness term makes the between-group gap 90× worse. The results held over 3 random seeds and in money units.

## 3. Additional Information

On top of the research code, I built FairFare, a live web app (FastAPI + React) with Rider, Driver and Control room screens and 9 allocation rules. It runs on New York, Chicago (real 2019 taxi trips) and Bengaluru (synthetic). On Chicago's test week, FairFare brought the part-time/full-time ratio from 2.31 (paper's rule) to 1.00, at a cost of 4.6% of total value.

My work has some limitations: the paper's prediction module gave no measurable gain in my setup, my method raises the variance of total earnings by design, and its service rate is about 2 points lower (62.7% vs 64.6%). I have written this up as a progress report and a paper draft.
