# IPO-Watcher

Daily pre-close watcher for Indian Mainboard and SME IPOs that tracks unofficial grey market pricing and key subscription metrics to support apply-or-skip decisions.

## Language

**Open IPO**:
An Indian Mainboard or SME public issue currently accepting bids on NSE or BSE on the run date.
_Avoid_: Live issue, active listing

**Closing Today**:
An **Open IPO** whose bidding window closes on the current trading day (standard exchange close is 5:00 PM IST; some brokers cut off UPI mandates earlier).
_Avoid_: Last day IPO, expiring IPO

**Grey Market Premium (GMP)**:
The unofficial per-share premium (or discount) quoted in the unregulated grey market above or below the upper issue price.
_Avoid_: Official premium, exact market price

**GMP Range**:
The low-to-high spread of **GMP** quotes across multiple independent trackers when they disagree on the same day. Cards highlight the midpoint/average as the primary decision number and show the exact range as a subtle caption.
_Avoid_: Variance, error margin

**Industry P/E**:
The reference sector price-to-earnings multiple used alongside an IPO's own P/E ratio. An IPO's P/E is only shown when a valid **Industry P/E** reference is available.
_Avoid_: Standalone P/E

**Verdict Badge**:
A quick conservative signal rendered on each card: `APPLY` (4 PM only — Mainboard: low-end GMP ≥5%, Sub ≥2x, and either mid GMP >10% or mid GMP ≥6% with QIB ≥2x; SME: low-end GMP ≥20% and Sub ≥5x), `WATCH` (moderate demand, wide spread, or 10 AM morning cap), or `SKIP` (weak GMP or weak demand).
_Avoid_: Recommendation, buy rating

**Anchor Summary**:
A short quality indicator derived from the institutional anchor book (`Strong`, `Mixed`, `Weak`, or `None`), focused on domestic mutual funds, insurance, and sovereign participation.
_Avoid_: Anchor PDF dump

**Retail Allotment Odds**:
A rough allotment chance derived from the Retail subscription multiple (`~1 in N`, or `~100%` when Retail ≤1.05x).
_Avoid_: Guaranteed allotment

**Morning Watch**:
The daily 10:00 AM IST snapshot covering all **Open IPO** issues using the same compact card layout as **Pre-Close Snapshot**, with verdict badges capped at `WATCH` until institutional bids arrive. Also sends a separate **Listing Today** PNG card when IPOs are debuting that day.
_Avoid_: Simple morning view

**Listing Today**:
An IPO scheduled to debut/list on NSE or BSE on the current trading day. Shown only in the 10:00 AM **Morning Watch** as a separate `*-listings.png` image below the Open IPOs card.
_Avoid_: Debut list, opening bell sheet

**Pre-Close Snapshot**:
The daily summary captured one hour before standard **Closing Today** time (4:00 PM IST), prioritizing key decision parameters for **Closing Today** issues.
_Avoid_: Daily digest, end-of-day report
