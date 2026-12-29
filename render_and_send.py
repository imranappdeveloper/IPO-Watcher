#!/usr/bin/env python3
"""Render an IPO Watch dashboard PNG from JSON via headless Chrome
and optionally send it to Telegram via sendPhoto.

Usage:
  python3 render_and_send.py <data.json> [--out card.png] [--no-send]
"""

import argparse
import html
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

CHROME_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
]


def find_chrome() -> str:
    for p in CHROME_PATHS:
        if os.path.isfile(p):
            return p
    raise FileNotFoundError("Google Chrome or Brave Browser not found.")


def esc(val) -> str:
    return html.escape(str(val if val is not None else "N/A"))


def parse_numbers(val) -> list:
    s = str(val or "").replace(",", "").replace("−", "-")
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s)]
    if len(nums) >= 2 and nums[0] < 0 and nums[1] > 0 and s.lstrip().startswith("+"):
        nums[1] = abs(nums[1])
    return nums


def parse_gmp_pct(pct_str: str) -> float:
    """Return midpoint GMP % (handles negatives and ranges like '+3.5–10.6%')."""
    nums = parse_numbers(pct_str)
    return sum(nums) / len(nums) if nums else 0.0


def parse_qib(sub_breakdown: str) -> float:
    """Extract midpoint QIB subscription multiple from breakdown string."""
    m = re.search(r"QIB\s+([^·]+)", str(sub_breakdown or ""), flags=re.I)
    if not m or "n/a" in m.group(1).lower():
        return 0.0
    nums = parse_numbers(m.group(1))
    return sum(nums) / len(nums) if nums else 0.0


def format_retail_odds(sub_breakdown: str) -> str:
    """Estimate rough retail allotment odds from Retail subscription multiple."""
    m = re.search(r"Retail\s+([^·]+)", str(sub_breakdown or ""), flags=re.I)
    if not m or "n/a" in m.group(1).lower():
        return ""
    nums = parse_numbers(m.group(1))
    if not nums:
        return ""
    retail = sum(nums) / len(nums)
    if retail <= 0:
        return ""
    if retail <= 1.05:
        return "Odds ~100%"
    n = round(retail)
    return f"Odds ~1 in {n}"


def parse_rupees(val) -> float:
    nums = parse_numbers(val)
    return nums[0] if nums else 0.0


def has_wide_spread(gmp_pct: str) -> bool:
    nums = parse_numbers(gmp_pct)
    return len(nums) >= 2 and (max(nums) - min(nums)) >= 4.0


def compute_gmp_confidence(ipo: dict) -> dict:
    """Compute conservative GMP confidence pill (HIGH / MED / LOW) from spread & source count."""
    raw_pct = str(ipo.get("gmp_pct") or "").strip()
    nums = parse_numbers(raw_pct) if raw_pct and raw_pct.lower() != "n/a" else []
    spread = (max(nums) - min(nums)) if len(nums) >= 2 else 0.0
    raw_src = ipo.get("gmp_sources_count")
    src_n = raw_src if (isinstance(raw_src, int) and not isinstance(raw_src, bool) and raw_src >= 0) else None

    if not nums or spread > 5.0 or (src_n is not None and src_n <= 1):
        level = "LOW"
    elif spread <= 3.0 and (src_n is not None and src_n >= 3):
        level = "HIGH"
    else:
        level = "MED"

    cls = {"HIGH": "c-high", "MED": "c-med", "LOW": "c-low"}[level]
    label = f"{level} · {src_n}" if (src_n is not None and src_n > 0) else level
    return {"level": level, "label": label, "cls": cls, "sources_count": src_n}


def compute_verdict(ipo: dict, is_closing: bool) -> dict:
    """Compute conservative STRONG / NEUTRAL / WEAK verdict with 1-line reason & warning."""
    gmp_nums = parse_numbers(ipo.get("gmp_pct"))
    gmp_low = min(gmp_nums) if gmp_nums else 0.0
    gmp_mid = sum(gmp_nums) / len(gmp_nums) if gmp_nums else 0.0
    sub_mid = parse_gmp_pct(ipo.get("sub_total"))
    qib = parse_qib(ipo.get("sub_breakdown"))
    min_val = parse_rupees(ipo.get("min_invest"))
    is_sme = min_val >= 100000 or "sme" in str(ipo.get("category") or "").lower()
    wide = has_wide_spread(ipo.get("gmp_pct"))
    cap_tag = f"₹{min_val / 100000:.1f}L" if min_val >= 100000 else ""

    def make(key, rank, reason, warn="", dim=False):
        styles = {
            "STRONG": ("#34d399", "rgba(16,185,129,0.18)", "#10b981", "rgba(16,185,129,0.45)"),
            "NEUTRAL": ("#facc15", "rgba(234,179,8,0.16)", "#eab308", "#263549"),
            "WEAK": ("#fb7185", "rgba(244,63,94,0.14)", "#f43f5e", "#263549"),
        }
        fg, bg, dot, border = styles[key]
        return {
            "key": key, "rank": rank, "fg": fg, "bg": bg, "dot": dot,
            "border": border, "dim": dim, "reason": reason, "warn": warn,
        }

    # 9 AM: never emit STRONG before institutional QIB bids arrive.
    if not is_closing:
        if gmp_mid < 3.0 or (is_sme and gmp_mid < 10.0):
            if min_val >= 100000:
                prefix = "0% GMP" if gmp_mid <= 0.1 else "Low GMP"
                return make("WEAK", 2, f"{prefix} · High {cap_tag}", warn="SME", dim=True)
            reason = "No GMP gain" if gmp_mid <= 0.1 else "Low GMP"
            return make("WEAK", 2, reason, warn="SME" if is_sme else "", dim=True)
        reason = "Strong early · 3 PM" if gmp_mid >= 6.0 else "Check at 3 PM"
        warn = f"High {cap_tag}" if min_val >= 100000 else ("Wide spread" if wide else "")
        return make("NEUTRAL", 1, reason, warn=warn)

    # 3 PM Pre-Close: stricter SME vs Mainboard rules.
    if is_sme:
        if gmp_low >= 20.0 and sub_mid >= 5.0:
            return make("STRONG", 0, f"SME Sub {sub_mid:.1f}x", warn="Wide spread" if wide else "")
        if gmp_mid >= 10.0 and sub_mid >= 2.0:
            warn = f"High {cap_tag}" if min_val >= 100000 else "SME"
            return make("NEUTRAL", 1, f"SME · low end {gmp_low:.1f}%", warn=warn)
        if min_val >= 100000:
            prefix = "0% GMP" if gmp_mid <= 0.1 else ("Thin sub" if gmp_mid >= 10.0 else "Low GMP")
            return make("WEAK", 2, f"{prefix} · High {cap_tag}", warn="SME", dim=True)
        return make("WEAK", 2, "Low SME safety", warn="SME", dim=True)

    # Mainboard 3 PM Pre-Close
    if gmp_low >= 5.0 and sub_mid >= 2.0 and (gmp_mid > 10.0 or (gmp_mid >= 6.0 and qib >= 2.0)):
        reason = f"Strong QIB {qib:.1f}x" if qib >= 2.0 else f"High GMP · Sub {sub_mid:.1f}x"
        return make("STRONG", 0, reason, warn="Wide spread" if wide else "")

    if gmp_mid >= 3.0:
        if gmp_low < 5.0 and qib >= 2.0:
            reason = f"QIB {qib:.1f}x · low {gmp_low:.1f}%"
        elif sub_mid < 2.0 and gmp_mid >= 6.0:
            reason = f"Thin sub {sub_mid:.1f}x"
        else:
            reason = f"QIB {qib:.1f}x · wait" if qib > 0 else "QIB N/A · wait"
        return make("NEUTRAL", 1, reason, warn="Wide spread" if wide else "")

    reason = "No GMP gain" if gmp_mid <= 0.1 else "Low GMP"
    return make("WEAK", 2, reason, dim=True)


def format_trend(raw) -> str:
    """Return subtle colored HTML arrow for optional gmp_trend field."""
    s = str(raw or "").strip()
    if not s:
        return ""
    low = s.lower()
    if low == "up" or s.startswith("↑") or s.startswith("+"):
        txt = "↑" if low == "up" else esc(s)
        return f' <span class="trend-up">{txt}</span>'
    if low == "down" or s.startswith("↓") or s.startswith("-"):
        txt = "↓" if low == "down" else esc(s)
        return f' <span class="trend-dn">{txt}</span>'
    txt = "→" if low == "flat" else esc(s)
    return f' <span class="trend-fl">{txt}</span>'


def parse_range_parts(val) -> tuple[bool, float, float, float]:
    """Return (is_range, low, high, avg) for numeric strings like '₹784–₹1,008'."""
    nums = parse_numbers(val)
    if not nums:
        return (False, 0.0, 0.0, 0.0)
    if len(nums) >= 2 and abs(nums[1] - nums[0]) > 1e-6:
        lo, hi = min(nums[0], nums[1]), max(nums[0], nums[1])
        return (True, lo, hi, (lo + hi) / 2.0)
    return (False, nums[0], nums[0], nums[0])


def format_inr(num: float, decimals: int = 0) -> str:
    """Format a number with Indian grouping (e.g. 160000 -> 1,60,000)."""
    sign = "-" if num < 0 else ""
    n = abs(num)
    if decimals > 0 and abs(n - round(n)) > 1e-6:
        int_part, dec_part = f"{n:.{decimals}f}".split(".")
        dec_str = f".{dec_part.rstrip('0')}" if dec_part.rstrip("0") else ""
    else:
        int_part = str(int(round(n)))
        dec_str = ""
    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        chunks = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        grouped = ",".join(reversed(chunks)) + "," + last3
    return f"{sign}₹{grouped}{dec_str}"


def format_profit_display(raw_profit) -> tuple[str, str, str]:
    """Return (hero_text, range_caption, label) with midpoint highlighted for ranges."""
    raw = str(raw_profit or "N/A").strip()
    is_range, lo, hi, avg = parse_range_parts(raw)
    if not is_range:
        return (esc(raw), "", "EST. PROFIT")
    cap = f"{format_inr(lo)}–{format_inr(hi)}"
    return (f"~{format_inr(avg)}", cap, "AVG PROFIT")


def format_gmp_display(raw_pct, raw_rs, trend_html: str) -> tuple[str, str]:
    """Return (primary_html, caption_html) with midpoint highlighted for ranges."""
    p_range, p_lo, p_hi, p_avg = parse_range_parts(raw_pct)
    r_range, r_lo, r_hi, r_avg = parse_range_parts(raw_rs)
    pct_str = f"{p_avg:+.1f}%" if p_range else esc(raw_pct)
    if r_range:
        rs_str = format_inr(r_avg, decimals=1)
    else:
        rs_str = esc(raw_rs)
    cap_parts = []
    if p_range:
        cap_parts.append(f"{p_lo:.1f}–{p_hi:.1f}%")
    if r_range:
        lo_s = f"{r_lo:g}"
        hi_s = f"{r_hi:g}"
        cap_parts.append(f"₹{lo_s}–{hi_s}")
    primary = f'GMP <strong class="tabular">{pct_str}</strong> ({rs_str}){trend_html}'
    cap_html = f'<span class="range-cap">{" · ".join(cap_parts)}</span>' if cap_parts else ""
    return (primary, cap_html)


def format_est_listing(raw_est) -> str:
    """Highlight midpoint when est_listing is a range."""
    raw = str(raw_est or "").strip()
    if not raw or raw.lower() == "n/a":
        return ""
    is_range, _, _, avg = parse_range_parts(raw)
    if not is_range:
        return esc(raw)
    return f"~{format_inr(avg, decimals=1)}"


def format_pe_with_industry(ipo: dict) -> str:
    """Show P/E ONLY when industry_pe is also present; color cheaper green / richer amber."""
    pe_raw = ipo.get("pe_ratio")
    ind_raw = ipo.get("industry_pe")
    if not pe_raw or not ind_raw:
        return ""
    pe_s = str(pe_raw).strip()
    ind_s = str(ind_raw).strip()
    if pe_s.lower() == "n/a" or ind_s.lower() == "n/a":
        return ""
    pe_nums = parse_numbers(pe_s)
    ind_nums = parse_numbers(ind_s)
    if not pe_nums or not ind_nums:
        return ""
    pe_val = sum(pe_nums) / len(pe_nums)
    ind_val = sum(ind_nums) / len(ind_nums)
    cls = "pe-good" if pe_val <= ind_val else "pe-rich"
    pe_lbl = pe_s if pe_s.lower().startswith("p/e") else f"P/E {pe_s}"
    ind_lbl = ind_s if ind_s.lower().startswith("ind") else f"ind {ind_s}"
    return f'<span class="{cls}">{esc(pe_lbl)}</span> <span class="pe-ref">({esc(ind_lbl)})</span>'


def has_live_sub_breakdown(sub_breakdown: str) -> bool:
    """Return True if at least one of QIB/NII/Retail has a numeric value (not N/A)."""
    s = str(sub_breakdown or "").strip()
    if not s:
        return False
    return bool(re.search(r"(QIB|NII|Retail)\s+-?\d", s, flags=re.I))


def format_sub_strip(sub_breakdown: str) -> str:
    """Format compact dark sub strip with | dividers and Retail Allotment Odds."""
    if not has_live_sub_breakdown(sub_breakdown):
        return ""
    parts = [p.strip() for p in str(sub_breakdown).split("·") if p.strip()]
    formatted = []
    for p in parts:
        p = re.sub(r"^Retail\b", "Ret", p, flags=re.I)
        m = re.match(r"^(QIB|NII|Ret)\s+(.*)$", p, flags=re.I)
        if m:
            lbl, val = m.group(1), m.group(2)
            formatted.append(f'{esc(lbl)} <strong>{esc(val)}</strong>')
        else:
            formatted.append(esc(p))
    odds_txt = format_retail_odds(sub_breakdown)
    odds_html = f'<span class="odds-tag">{esc(odds_txt)}</span>' if odds_txt else ""
    sep = '<span class="sep">|</span>'
    return f'<div class="sub-strip"><span>{sep.join(formatted)}</span>{odds_html}</div>'


def format_anchor_html(raw_anchor) -> str:
    """Colorize Anchor Summary text."""
    a = str(raw_anchor or "").strip()
    if not a or a.lower() == "n/a":
        return ""
    alow = a.lower()
    if alow.startswith("strong"):
        return f'Anchor: <span class="anc-strong">{esc(a)}</span>'
    if alow.startswith("weak"):
        return f'Anchor: <span class="anc-weak">{esc(a)}</span>'
    if alow.startswith("mixed"):
        return f'Anchor: <span class="anc-mixed">{esc(a)}</span>'
    return f"Anchor: {esc(a)}"


def format_short_cat(cat) -> str:
    s = str(cat or "").strip()
    return "Main" if s.lower() == "mainboard" else s


def format_lot_short(raw_lot) -> str:
    s = str(raw_lot or "").strip()
    s = s.replace(" (Min 2 lots)", " × 2")
    return s


def sub_bar_width(sub_str: str) -> int:
    """Log-scale subscription bar width (4–100%)."""
    val = parse_gmp_pct(sub_str)
    if val <= 0:
        return 4
    return min(100, round(math.log10(val + 1) / math.log10(30) * 100))


def format_sources(raw) -> str:
    items = [s.strip() for s in str(raw or "").split(",") if s.strip()]
    if len(items) > 2:
        return f"{items[0]}, {items[1]} +{len(items) - 2}"
    if items:
        return ", ".join(items)
    return "Chittorgarh, InvestorGain"


CARDS_PER_PAGE = 2


def chunk_items(items: list, size: int = CARDS_PER_PAGE) -> list[list]:
    """Split a list into pages of at most `size` items."""
    if not items:
        return [[]]
    return [items[i : i + size] for i in range(0, len(items), size)]


def compute_canvas_height(shown: list) -> int:
    """Compute crisp dynamic canvas height for a page of cards."""
    if not shown:
        return 240 + 52
    total_cards_h = 0
    for item in shown:
        ch = 114
        if parse_range_parts(item.get("est_profit"))[0]:
            ch += 10
        if has_live_sub_breakdown(item.get("sub_breakdown")):
            ch += 22
        has_q = bool(
            (item.get("issue_size") and str(item.get("issue_size")).lower() != "n/a")
            or (item.get("fresh_pct") not in (None, "") and str(item.get("fresh_pct")).lower() != "n/a")
            or format_pe_with_industry(item)
        )
        has_meta = bool(item.get("close_date") or item.get("listing_date") or item.get("closing_today") or item.get("lot_note"))
        if has_q:
            ch += 16
            if item.get("anchor_summary") or item.get("lot_note"):
                ch += 16
        elif has_meta or item.get("anchor_summary"):
            ch += 16
            if item.get("anchor_summary") and (item.get("close_date") or item.get("listing_date") or item.get("closing_today")):
                ch += 16
        total_cards_h += ch + 9
    return 162 + 52 + total_cards_h


def render_html(data: dict, page_enriched: list | None = None, page_idx: int = 1, total_pages: int = 1) -> str:
    """Render mobile-first 390px Dark Signal Board with STRONG/NEUTRAL/WEAK verdicts."""
    mode = (data.get("mode") or "all").lower()
    is_closing = mode == "closing"
    raw_ipos = data.get("ipos", [])
    ipos = [i for i in raw_ipos if i.get("closing_today")] if is_closing else raw_ipos
    closing_n = sum(1 for i in raw_ipos if i.get("closing_today"))

    all_enriched = [(i, compute_verdict(i, is_closing)) for i in ipos]
    all_enriched.sort(key=lambda pair: pair[1]["rank"])
    counts = {
        "STRONG": sum(1 for _, v in all_enriched if v["key"] == "STRONG"),
        "NEUTRAL": sum(1 for _, v in all_enriched if v["key"] == "NEUTRAL"),
        "WEAK": sum(1 for _, v in all_enriched if v["key"] == "WEAK"),
    }
    enriched = page_enriched if page_enriched is not None else all_enriched

    time_label = esc(data.get("time_label") or ("3:00 PM IST" if is_closing else "9:00 AM IST"))
    date_label = esc(data.get("date_label", ""))
    kicker_cls = "kicker urgent" if is_closing else "kicker"
    title = data.get("title") or ("Pre-Close Decision" if is_closing else "Morning Watch")
    empty_msg = "No IPOs closing today." if is_closing else "No open IPOs today."
    footer_right = "Check UPI cutoff ~4:30 PM" if is_closing else "GMP unofficial"
    page_tag = f' <span class="page-pill">PAGE {page_idx}/{total_pages}</span>' if total_pages > 1 else ""
    rules_line = (
        "<strong>Rules:</strong> STRONG = low-end GMP &amp; sub pass threshold · NEUTRAL = mixed/wide gap · WEAK = low/flat GMP."
        if is_closing
        else "<strong>9 AM rule:</strong> Capped at NEUTRAL until 3 PM live QIB bids arrive."
    )

    summary_html = f"""
  <div class="summary">
    <div class="sum-box sum-strong"><span class="sum-n tabular">{counts['STRONG']}</span><span class="sum-l">STRONG</span></div>
    <div class="sum-box sum-neutral"><span class="sum-n tabular">{counts['NEUTRAL']}</span><span class="sum-l">NEUTRAL</span></div>
    <div class="sum-box sum-weak"><span class="sum-n tabular">{counts['WEAK']}</span><span class="sum-l">WEAK</span></div>
  </div>""" if enriched else ""

    cards = []
    if not enriched:
        cards.append(f'<div class="empty">{empty_msg}</div>')
    else:
        for i, v in enriched:
            bar_w = sub_bar_width(i.get("sub_total"))
            warn_html = f'<span class="warn-tag">{esc(v["warn"])}</span>' if v["warn"] else ""
            today_html = (
                '<span class="today-pill">TODAY</span>'
                if (not is_closing and i.get("closing_today"))
                else ""
            )
            dim_cls = " card-dim" if v["dim"] else ""

            # Shorten verbose morning reasons so badge row stays cleanly on 1 line
            reason_txt = str(v["reason"]).replace("Strong early · 3 PM", "Strong · 3 PM").replace("Check at 3 PM", "Check · 3 PM")

            # Average-first profit & GMP display (range shown as subtle caption)
            hero_val, hero_cap, hero_lbl = format_profit_display(i.get("est_profit"))
            hero_cap_html = f'<div class="hero-cap tabular">{hero_cap}</div>' if hero_cap else ""
            trend_html = format_trend(i.get("gmp_trend"))
            gmp_primary, gmp_cap = format_gmp_display(i.get("gmp_pct"), i.get("gmp"), trend_html)
            conf = compute_gmp_confidence(i)
            conf_pill = f'<span class="conf-pill {conf["cls"]}">{esc(conf["label"])}</span>'

            # Row 1: Category | Band -> Est. Listing (midpoint)  ||  Min Invest
            sep = '<span class="sep">|</span>'
            cat_short = format_short_cat(i.get("category"))
            band = esc(i.get("band")) if i.get("band") else ""
            est_l = format_est_listing(i.get("est_listing"))
            band_txt = f"{band} → {est_l}" if (band and est_l) else (band or est_l)
            r1_left_parts = [p for p in [esc(cat_short) if cat_short else "", f"<strong>{band_txt}</strong>" if band_txt else ""] if p]
            r1_left = sep.join(r1_left_parts)
            r1_right = f'Min <strong>{esc(i.get("min_invest"))}</strong>' if i.get("min_invest") else ""
            row1_html = f'<div class="u-row"><span>{r1_left}</span><span class="r-val">{r1_right}</span></div>' if (r1_left or r1_right) else ""

            # Sub strip (only when QIB/NII/Retail has live numbers)
            sub_strip_html = format_sub_strip(i.get("sub_breakdown"))

            # Row 2: Issue Size | Fresh % | P/E (only with Industry P/E)  ||  Close -> List
            q_parts = []
            if i.get("issue_size") and str(i.get("issue_size")).lower() != "n/a":
                q_parts.append(esc(i.get("issue_size")))
            if i.get("fresh_pct") not in (None, "") and str(i.get("fresh_pct")).lower() != "n/a":
                fp = str(i.get("fresh_pct")).strip()
                if not fp.endswith("%"):
                    fp = f"{fp}%"
                q_parts.append(f"Fresh {esc(fp)}")
            pe_html = format_pe_with_industry(i)
            if pe_html:
                q_parts.append(pe_html)
            anchor_html = format_anchor_html(i.get("anchor_summary"))
            lot_txt = format_lot_short(i.get("lot_note"))

            if i.get("closing_today"):
                date_left = '<span class="close-today">Today</span>'
            elif i.get("close_date"):
                date_left = esc(i.get("close_date"))
            else:
                date_left = ""
            list_right = esc(i.get("listing_date")) if i.get("listing_date") else ""
            if date_left and list_right:
                dates_txt = f"{date_left} → {list_right}"
            elif list_right:
                dates_txt = f"List {list_right}"
            else:
                dates_txt = date_left

            # Place Anchor & Lot cleanly with balanced left/right alignment (no half-empty rows)
            row3_html = ""
            r2_left = sep.join(q_parts)
            if r2_left:
                if anchor_html or lot_txt:
                    if len(q_parts) <= 2 and not lot_txt and anchor_html and len(str(i.get("anchor_summary", ""))) <= 16:
                        q_parts.append(anchor_html)
                        r2_left = sep.join(q_parts)
                    else:
                        row3_html = f'<div class="u-row"><span class="anc-cell">{anchor_html or "&nbsp;"}</span><span class="r-val lot-cell">{esc(lot_txt)}</span></div>'
                row2_html = f'<div class="u-row"><span>{r2_left}</span><span class="r-val">{dates_txt}</span></div>'
            else:
                # No quality metrics yet: balance dates on left, lot_note on right
                if anchor_html:
                    row2_html = f'<div class="u-row"><span class="anc-cell">{anchor_html}</span><span class="r-val">{dates_txt}</span></div>' if dates_txt else f'<div class="u-row"><span class="anc-cell">{anchor_html}</span><span class="r-val lot-cell">{esc(lot_txt)}</span></div>'
                    if dates_txt and lot_txt:
                        row3_html = f'<div class="u-row"><span>{dates_txt}</span><span class="r-val lot-cell">{esc(lot_txt)}</span></div>'
                        row2_html = f'<div class="u-row"><span class="anc-cell">{anchor_html}</span></div>'
                else:
                    row2_html = f'<div class="u-row"><span>{dates_txt}</span><span class="r-val lot-cell">{esc(lot_txt)}</span></div>' if (dates_txt or lot_txt) else ""

            detail_html = f'<div class="detail-a3">{row1_html}{sub_strip_html}{row2_html}{row3_html}</div>' if (row1_html or sub_strip_html or row2_html or row3_html) else ""

            cards.append(
                f"""
        <div class="card{dim_cls}" style="border-color:{v['border']}; border-left: 4px solid {v['dot']};">
          <div class="top-row">
            <div class="left-col">
              <div class="name">{esc(i.get("name"))}</div>
              <div class="badge-row">
                <span class="badge" style="color:{v['fg']}; background:{v['bg']};">{v['key']}</span>
                <span class="reason">{esc(reason_txt)}</span>
                {warn_html}
                {today_html}
              </div>
            </div>
            <div class="right-col">
              <div class="hero-profit tabular" style="color:{v['fg']};">{hero_val}</div>
              {hero_cap_html}
              <div class="hero-lbl">{hero_lbl}</div>
            </div>
          </div>
          <div class="stat-row">
            <span class="stat">{gmp_primary}{gmp_cap}{conf_pill}</span>
            <span class="stat">Sub <strong class="tabular">{esc(i.get("sub_total"))}</strong></span>
          </div>
          <div class="bar-track">
            <div class="bar-fill" style="width:{bar_w}%; background:{v['dot']};"></div>
          </div>
          {detail_html}
        </div>
        """
            )

    sources_txt = esc(format_sources(data.get("sources")))
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 390px;
    background: #0b121c;
    padding: 16px 14px;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Segoe UI", sans-serif;
    color: #f8fafc;
    -webkit-font-smoothing: antialiased;
  }}
  .tabular {{ font-variant-numeric: tabular-nums; }}
  .hdr {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-bottom: 11px;
    border-bottom: 1px solid #1f2d40;
    margin-bottom: 12px;
    gap: 10px;
  }}
  .kicker {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
    text-transform: uppercase;
    color: #38bdf8;
  }}
  .kicker.urgent {{ color: #fb7185; }}
  .title {{
    font-size: 20px;
    font-weight: 900;
    letter-spacing: -0.3px;
    color: #f8fafc;
    margin-top: 2px;
    display: flex;
    align-items: center;
    gap: 8px;
    white-space: nowrap;
  }}
  .page-pill {{
    color: #e2e8f0;
    background: #1e293b;
    border: 1px solid #334155;
    padding: 2px 7px;
    border-radius: 6px;
    font-size: 9.5px;
    font-weight: 800;
    letter-spacing: 0.4px;
    white-space: nowrap;
  }}
  .count-chip {{
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 6px 11px;
    text-align: center;
    flex-shrink: 0;
  }}
  .cc-v {{ font-size: 18px; font-weight: 900; line-height: 1; color: #fbbf24; }}
  .cc-l {{ font-size: 9px; font-weight: 700; letter-spacing: 0.4px; color: #94a3b8; margin-top: 2px; }}
  .summary {{
    display: flex;
    gap: 6px;
    margin-bottom: 12px;
  }}
  .sum-box {{
    flex: 1;
    border-radius: 10px;
    padding: 6px 8px;
    text-align: center;
  }}
  .sum-n {{ font-size: 15px; font-weight: 900; }}
  .sum-l {{ font-size: 10px; font-weight: 800; margin-left: 3px; letter-spacing: 0.3px; }}
  .sum-strong {{ background: rgba(16,185,129,0.12); border: 1px solid rgba(16,185,129,0.3); color: #34d399; }}
  .sum-strong .sum-l {{ color: #a7f3d0; }}
  .sum-neutral {{ background: rgba(234,179,8,0.11); border: 1px solid rgba(234,179,8,0.28); color: #facc15; }}
  .sum-neutral .sum-l {{ color: #fef08a; }}
  .sum-weak {{ background: rgba(244,63,94,0.10); border: 1px solid rgba(244,63,94,0.24); color: #fb7185; }}
  .sum-weak .sum-l {{ color: #fecdd3; }}
  .stack {{ display: flex; flex-direction: column; gap: 9px; }}
  .card {{
    background: #16202e;
    border-radius: 13px;
    border: 1px solid #263549;
    padding: 11px 13px;
  }}
  .card-dim {{ opacity: 0.62; }}
  .empty {{
    background: #16202e;
    border-radius: 13px;
    border: 1px solid #263549;
    padding: 28px 16px;
    text-align: center;
    font-size: 13px;
    color: #94a3b8;
  }}
  .top-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }}
  .left-col {{ min-width: 0; flex: 1; }}
  .right-col {{ text-align: right; flex-shrink: 0; }}
  .name {{
    font-size: 14.5px;
    font-weight: 800;
    color: #f8fafc;
    line-height: 1.15;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .badge-row {{
    display: flex;
    align-items: center;
    gap: 5px;
    flex-wrap: nowrap;
    margin-top: 4px;
    white-space: nowrap;
  }}
  .badge {{
    font-size: 9.5px;
    font-weight: 900;
    letter-spacing: 0.35px;
    padding: 1.5px 6.5px;
    border-radius: 5px;
    flex-shrink: 0;
  }}
  .reason {{ font-size: 10.2px; font-weight: 600; color: #cbd5e1; }}
  .warn-tag {{
    font-size: 8.8px;
    font-weight: 700;
    color: #fbbf24;
    background: rgba(251,191,36,0.12);
    padding: 1px 5px;
    border-radius: 4px;
    flex-shrink: 0;
  }}
  .today-pill {{
    font-size: 8.5px;
    font-weight: 800;
    color: #fb7185;
    background: rgba(244,63,94,0.16);
    border: 1px solid rgba(244,63,94,0.35);
    padding: 0.5px 5px;
    border-radius: 4px;
    letter-spacing: 0.3px;
    flex-shrink: 0;
  }}
  .hero-profit {{ font-size: 17px; font-weight: 900; line-height: 1.08; }}
  .hero-cap {{ font-size: 8.5px; font-weight: 600; color: #94a3b8; margin-top: 1px; line-height: 1.1; }}
  .hero-lbl {{ font-size: 7.8px; font-weight: 700; color: #64748b; margin-top: 2px; letter-spacing: 0.35px; }}
  .stat-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 8px;
    font-size: 10.6px;
    white-space: nowrap;
  }}
  .stat {{ color: #94a3b8; display: inline-flex; align-items: baseline; gap: 2px; }}
  .stat strong {{ color: #f8fafc; }}
  .range-cap {{ font-size: 8.8px; color: #64748b; margin-left: 4px; font-weight: 500; }}
  .conf-pill {{
    font-size: 7.8px;
    font-weight: 800;
    letter-spacing: 0.3px;
    padding: 1px 4.5px;
    border-radius: 4px;
    margin-left: 4px;
    vertical-align: middle;
    white-space: nowrap;
    flex-shrink: 0;
  }}
  .c-high {{ color: #34d399; background: rgba(16,185,129,0.14); border: 1px solid rgba(16,185,129,0.32); }}
  .c-med {{ color: #fbbf24; background: rgba(245,158,11,0.13); border: 1px solid rgba(245,158,11,0.30); }}
  .c-low {{ color: #fb7185; background: rgba(244,63,94,0.12); border: 1px solid rgba(244,63,94,0.28); }}
  .bar-track {{
    height: 4px;
    border-radius: 99px;
    background: #263549;
    margin-top: 4px;
    overflow: hidden;
  }}
  .bar-fill {{
    height: 100%;
    border-radius: 99px;
  }}
  .detail-a3 {{
    margin-top: 7px;
    padding-top: 6px;
    border-top: 1px solid #223044;
    font-size: 9.4px;
    color: #94a3b8;
    line-height: 1.38;
    display: flex;
    flex-direction: column;
    gap: 3px;
  }}
  .u-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    white-space: nowrap;
  }}
  .u-row strong {{ color: #e2e8f0; font-weight: 700; }}
  .r-val {{ text-align: right; flex-shrink: 0; }}
  .anc-cell {{ overflow: hidden; text-overflow: ellipsis; }}
  .lot-cell {{ color: #64748b; font-size: 9px; }}
  .sep {{ color: #334155; margin: 0 4px; }}
  .sub-strip {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: #101925;
    border-radius: 5px;
    padding: 3px 7px;
    font-size: 9.2px;
    color: #cbd5e1;
    white-space: nowrap;
    margin: 1px 0;
  }}
  .sub-strip strong {{ color: #f8fafc; }}
  .odds-tag {{ color: #38bdf8; font-weight: 700; }}
  .pe-ref {{ color: #64748b; font-weight: 500; }}
  .pe-good {{ color: #34d399; font-weight: 700; }}
  .pe-rich {{ color: #fbbf24; font-weight: 700; }}
  .anc-strong {{ color: #34d399; font-weight: 700; }}
  .anc-mixed {{ color: #fbbf24; font-weight: 700; }}
  .anc-weak {{ color: #fb7185; font-weight: 700; }}
  .trend-up {{ color: #34d399; font-weight: 800; }}
  .trend-dn {{ color: #fb7185; font-weight: 800; }}
  .trend-fl {{ color: #94a3b8; font-weight: 700; }}
  .close-today {{ color: #fb7185; font-weight: 800; }}
  .trust-note {{
    margin-top: 10px;
    padding: 7px 10px;
    background: #101925;
    border: 1px solid #1f2d40;
    border-radius: 8px;
    font-size: 8.7px;
    line-height: 1.42;
    color: #94a3b8;
  }}
  .trust-note strong {{ color: #cbd5e1; }}
  .ftr {{
    margin-top: 8px;
    padding-bottom: 2px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 10px;
    color: #64748b;
  }}
</style>
</head>
<body>
  <div class="hdr">
    <div>
      <div class="{kicker_cls}">{time_label} · {date_label}</div>
      <div class="title">{esc(title)}{page_tag}</div>
    </div>
    <div class="count-chip">
      <div class="cc-v tabular">{closing_n}</div>
      <div class="cc-l">CLOSING</div>
    </div>
  </div>
  {summary_html}
  <div class="stack">{''.join(cards)}</div>
  <div class="trust-note">
    <div><strong>Note:</strong> Data signal only — not SEBI-registered advice. GMP is unofficial.</div>
    <div>{rules_line}</div>
  </div>
  <div class="ftr">
    <span>{sources_txt}</span>
    <span>{footer_right}</span>
  </div>
</body>
</html>
"""


def build_caption(data: dict) -> str:
    mode = (data.get("mode") or "all").lower()
    is_closing = mode == "closing"
    raw_ipos = data.get("ipos", [])
    items = [i for i in raw_ipos if i.get("closing_today")] if is_closing else raw_ipos
    enriched = sorted(((i, compute_verdict(i, is_closing)) for i in items), key=lambda p: p[1]["rank"])
    if is_closing:
        lines = [f"📊 IPO Pre-Close · {data.get('date_label', '')} ({len(items)} Closing Today)"]
    else:
        closing_n = sum(1 for i in raw_ipos if i.get("closing_today"))
        lines = [f"📊 IPO Morning Watch · {data.get('date_label', '')} ({len(items)} Open, {closing_n} Closing Today)"]
    if enriched:
        lines.append("")
        for i, v in enriched:
            icon = "🟢" if v["key"] == "STRONG" else "🟡" if v["key"] == "NEUTRAL" else "🔴"
            suffix = " · Closes TODAY" if (not is_closing and i.get("closing_today")) else ""
            lines.append(f"{icon} [{v['key']}] {i['name']} — GMP {i['gmp']} ({i['gmp_pct']}) · Sub {i['sub_total']}{suffix}")
    site_url = os.environ.get("IPO_SITE_URL", "").strip()
    if site_url:
        lines.extend(["", f"🌐 Full dashboard: {site_url}"])
    return "\n".join(lines)[:1000]


def load_env(path: str) -> dict:
    env = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def send_telegram_photo(png_path: str, caption: str):
    env_path = os.environ.get("TELEGRAM_NOTIFY_ENV", os.path.expanduser("~/.config/telegram-notify.env"))
    env = load_env(env_path)
    token = env["TELEGRAM_BOT_TOKEN"]
    chat_id = env["TELEGRAM_CHAT_ID"]
    cmd = [
        "/usr/bin/curl",
        "-fsS",
        "--max-time", "20",
        "--retry", "3",
        "--retry-delay", "5",
        "-X", "POST",
        f"https://api.telegram.org/bot{token}/sendPhoto",
        "-F", f"chat_id={chat_id}",
        "-F", f"photo=@{png_path}",
        "-F", f"caption={caption}",
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


def render_listings_html(data: dict) -> str:
    """Render mobile-first 390px Option D (3-Tile Metric Grid) for IPOs listing today (9 AM only)."""
    listings = data.get("listings_today") or []
    time_label = esc(data.get("time_label") or "9:00 AM IST")
    date_label = esc(data.get("date_label", ""))
    sources_txt = esc(format_sources(data.get("sources")))

    cards = []
    for item in listings:
        p_range, p_lo, p_hi, p_avg = parse_range_parts(item.get("gmp_pct"))
        r_range, r_lo, r_hi, r_avg = parse_range_parts(item.get("gmp"))
        if p_avg >= 10.0:
            fg, border_top = "#34d399", "#10b981"
        elif p_avg >= 0.0:
            fg, border_top = "#facc15", "#eab308"
        else:
            fg, border_top = "#fb7185", "#f43f5e"

        cat_short = format_short_cat(item.get("category"))
        sub_raw = str(item.get("sub_total") or "").strip()
        tag_parts = [p for p in [cat_short, sub_raw if sub_raw and sub_raw.lower() != "n/a" else ""] if p]
        tag_txt = " · ".join(tag_parts)

        # Tile 1: Issue -> Est. Listing
        issue_raw = str(item.get("issue_price") or "N/A").strip()
        est_raw = str(item.get("est_listing") or "").strip()
        est_is_range, est_lo, est_hi, est_avg = parse_range_parts(est_raw)
        if est_raw and est_raw.lower() != "n/a":
            est_disp = f"~{format_inr(est_avg, decimals=1)}" if est_is_range else esc(est_raw)
            tile1_val = f"{esc(issue_raw)}→{est_disp}"
            tile1_sub = f"{format_inr(est_lo)}–{format_inr(est_hi)}" if est_is_range else esc(str(item.get("exchange") or "").strip() or "—")
        else:
            tile1_val = esc(issue_raw)
            tile1_sub = esc(str(item.get("exchange") or "").strip() or "—")

        # Tile 2: GMP % + ₹/sh
        gmp_pct_raw = str(item.get("gmp_pct") or "N/A").strip()
        gmp_rs_raw = str(item.get("gmp") or "").strip()
        gmp_pct_disp = f"{p_avg:+.1f}%" if p_range else esc(gmp_pct_raw)
        if r_range:
            tile2_sub = f"₹{r_lo:g}–₹{r_hi:g}/sh"
        elif gmp_rs_raw and gmp_rs_raw.lower() != "n/a":
            sign = "+" if (not gmp_rs_raw.startswith(("-", "+")) and r_avg > 0) else ""
            tile2_sub = f"{sign}{esc(gmp_rs_raw)}/sh"
        else:
            tile2_sub = "—"

        # Tile 3: Est. Profit / Lot
        profit_val, profit_cap, _ = format_profit_display(item.get("est_profit"))
        profit_lbl = "AVG PROFIT" if profit_cap else ("EST. LOSS" if p_avg < 0 else "EST. PROFIT")
        lot_raw = str(item.get("lot_size") or "").strip()
        if lot_raw and lot_raw.lower() != "n/a":
            tile3_sub = esc(lot_raw if "/lot" in lot_raw.lower() else f"{lot_raw}/lot")
        else:
            tile3_sub = esc(profit_cap) if profit_cap else "—"

        cards.append(
            f"""
    <div class="card" style="border-top: 3px solid {border_top};">
      <div class="top">
        <div class="nm">{esc(item.get("name"))}</div>
        {f'<div class="tag">{esc(tag_txt)}</div>' if tag_txt else ''}
      </div>
      <div class="grid">
        <div class="tile"><div class="tl">Issue → Est.</div><div class="tv tabular">{tile1_val}</div><div class="ts tabular">{tile1_sub}</div></div>
        <div class="tile"><div class="tl">GMP</div><div class="tv tabular" style="color:{fg};">{gmp_pct_disp}</div><div class="ts tabular">{tile2_sub}</div></div>
        <div class="tile"><div class="tl">{profit_lbl}</div><div class="tv tabular" style="color:{fg};">{profit_val}</div><div class="ts tabular">{tile3_sub}</div></div>
      </div>
    </div>
        """
        )

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 390px;
    background: #0b121c;
    padding: 16px 14px 18px;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Segoe UI", sans-serif;
    color: #f8fafc;
    -webkit-font-smoothing: antialiased;
  }}
  .tabular {{ font-variant-numeric: tabular-nums; }}
  .hdr {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-bottom: 11px;
    border-bottom: 1px solid #1f2d40;
    margin-bottom: 12px;
    gap: 10px;
  }}
  .kicker {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
    text-transform: uppercase;
    color: #34d399;
  }}
  .title {{
    font-size: 20px;
    font-weight: 900;
    letter-spacing: -0.3px;
    color: #f8fafc;
    margin-top: 2px;
  }}
  .count-chip {{
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 6px 11px;
    text-align: center;
    flex-shrink: 0;
  }}
  .cc-v {{ font-size: 18px; font-weight: 900; line-height: 1; color: #34d399; }}
  .cc-l {{ font-size: 9px; font-weight: 700; letter-spacing: 0.4px; color: #94a3b8; margin-top: 2px; }}
  .stack {{ display: flex; flex-direction: column; gap: 10px; }}
  .card {{
    background: #16202e;
    border-radius: 13px;
    border: 1px solid #263549;
    padding: 11px 12px;
  }}
  .top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 9px;
  }}
  .nm {{
    font-size: 14px;
    font-weight: 800;
    color: #f8fafc;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .tag {{
    font-size: 9px;
    font-weight: 700;
    color: #94a3b8;
    background: #223044;
    padding: 2px 7px;
    border-radius: 99px;
    white-space: nowrap;
    flex-shrink: 0;
  }}
  .grid {{
    display: grid;
    grid-template-columns: 1.25fr 0.85fr 1fr;
    gap: 6px;
  }}
  .tile {{
    background: #101925;
    border: 1px solid #1f2d40;
    border-radius: 9px;
    padding: 7px 8px;
  }}
  .tl {{
    font-size: 7.5px;
    font-weight: 700;
    color: #64748b;
    letter-spacing: 0.4px;
    text-transform: uppercase;
  }}
  .tv {{
    font-size: 12.6px;
    font-weight: 900;
    color: #f8fafc;
    margin-top: 2px;
    white-space: nowrap;
  }}
  .ts {{
    font-size: 8.3px;
    color: #64748b;
    margin-top: 1px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .ftr {{
    margin-top: 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 10px;
    color: #64748b;
  }}
</style>
</head>
<body>
  <div class="hdr">
    <div>
      <div class="kicker">{time_label} · {date_label}</div>
      <div class="title">Listing Today</div>
    </div>
    <div class="count-chip">
      <div class="cc-v tabular">{len(listings)}</div>
      <div class="cc-l">LISTING</div>
    </div>
  </div>
  <div class="stack">{''.join(cards)}</div>
  <div class="ftr">
    <span>{sources_txt}</span>
    <span>Lists ~10:00 AM · GMP unofficial</span>
  </div>
</body>
</html>
"""


def build_listings_caption(data: dict) -> str:
    listings = data.get("listings_today") or []
    lines = [f"🔔 IPOs Listing Today · {data.get('date_label', '')} ({len(listings)})"]
    if listings:
        lines.append("")
        for item in listings:
            gmp_p = item.get("gmp_pct") or "N/A"
            est_l = item.get("est_listing") or "N/A"
            issue = item.get("issue_price") or "N/A"
            lines.append(f"• {item.get('name')} ({item.get('category', '')}) — Issue {issue} · Est {est_l} ({gmp_p})")
    site_url = os.environ.get("IPO_SITE_URL", "").strip()
    if site_url:
        lines.extend(["", f"🌐 Full dashboard: {site_url}"])
    return "\n".join(lines)[:1000]


def _screenshot_html(chrome: str, html_str: str, out_path: Path, width: int, height: int):
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(html_str)
        html_path = tf.name
    try:
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=2",
                f"--window-size={width},{height}",
                f"--screenshot={out_path}",
                f"file://{html_path}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    finally:
        if os.path.exists(html_path):
            os.remove(html_path)


def send_telegram_album(png_paths: list[str], caption: str):
    """Send 2+ PNG pages as a single swipeable Telegram media group album."""
    env_path = os.environ.get("TELEGRAM_NOTIFY_ENV", os.path.expanduser("~/.config/telegram-notify.env"))
    env = load_env(env_path)
    token = env["TELEGRAM_BOT_TOKEN"]
    chat_id = env["TELEGRAM_CHAT_ID"]
    media = []
    files_args = []
    for idx, p in enumerate(png_paths):
        attach_name = f"page{idx + 1}"
        item = {"type": "photo", "media": f"attach://{attach_name}"}
        if idx == 0 and caption:
            item["caption"] = caption
        media.append(item)
        files_args.extend(["-F", f"{attach_name}=@{p}"])
    cmd = [
        "/usr/bin/curl",
        "-fsS",
        "--max-time", "30",
        "--retry", "3",
        "--retry-delay", "5",
        "-X", "POST",
        f"https://api.telegram.org/bot{token}/sendMediaGroup",
        "-F", f"chat_id={chat_id}",
        "-F", f"media={json.dumps(media)}",
        *files_args,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


def sync_report_to_git(repo_root: Path, paths: list[Path], label: str) -> None:
    """Auto-commit and push updated report files + site/data.json so GitHub Pages updates."""
    existing = [str(p.resolve()) for p in paths if p.exists()]
    if not existing:
        return
    try:
        subprocess.run(["git", "add", "--", *existing], cwd=repo_root, check=True, capture_output=True, text=True)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo_root)
        if diff.returncode == 0:
            print("Git sync: no changes to commit")
            return
        subprocess.run(
            ["git", "commit", "-m", f"data: update IPO report {label}"],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(["git", "push"], cwd=repo_root, check=True, capture_output=True, text=True)
        print(f"Git sync: pushed {label}")
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip().splitlines()
        msg = detail[-1] if detail else str(exc)
        print(f"Git sync warning: {msg}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("json_file")
    ap.add_argument("--out")
    ap.add_argument("--no-send", action="store_true")
    args = ap.parse_args()

    data = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    out_path = Path(args.out or Path(args.json_file).with_suffix(".png")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    mode = (data.get("mode") or "all").lower()
    is_closing = mode == "closing"
    raw_ipos = data.get("ipos", [])
    shown = [i for i in raw_ipos if i.get("closing_today")] if is_closing else raw_ipos
    listings_today = (data.get("listings_today") or []) if not is_closing else []
    width = 390
    chrome = find_chrome()

    rendered_paths: list[Path] = []
    # Render & send main Open/Closing dashboard (max 2 IPOs per page, album if 2+ pages)
    if shown or not listings_today:
        all_enriched = sorted(((i, compute_verdict(i, is_closing)) for i in shown), key=lambda p: p[1]["rank"])
        pages = chunk_items(all_enriched, CARDS_PER_PAGE)
        total_pages = len(pages)
        page_paths = []
        for idx, page_pairs in enumerate(pages, start=1):
            page_out = out_path if total_pages == 1 else out_path.with_name(f"{out_path.stem}-p{idx}{out_path.suffix}")
            page_items = [pair[0] for pair in page_pairs]
            height = compute_canvas_height(page_items)
            html_str = render_html(data, page_enriched=page_pairs, page_idx=idx, total_pages=total_pages)
            _screenshot_html(chrome, html_str, page_out, width, height)
            page_paths.append(str(page_out))
            rendered_paths.append(page_out)
            print(f"Rendered: {page_out}")

        if not args.no_send:
            caption = build_caption(data)
            if len(page_paths) == 1:
                send_telegram_photo(page_paths[0], caption)
                print("Telegram sendPhoto: OK")
            else:
                send_telegram_album(page_paths, caption)
                print(f"Telegram sendMediaGroup ({len(page_paths)} pages): OK")

    # Render & send separate Listing Today PNG (9:00 AM Morning Watch only)
    if listings_today:
        list_out = out_path.with_name(f"{out_path.stem}-listings{out_path.suffix}")
        list_h = 122 + len(listings_today) * 116
        _screenshot_html(chrome, render_listings_html(data), list_out, width, list_h)
        rendered_paths.append(list_out)
        print(f"Rendered: {list_out}")
        if not args.no_send:
            send_telegram_photo(str(list_out), build_listings_caption(data))
            print("Telegram sendPhoto (listings): OK")

    # Keep static website index in sync with latest reports/*.json
    repo_root = Path(__file__).resolve().parent
    reports_dir = repo_root / "reports"
    if reports_dir.is_dir():
        import build_site
        site_data_path = repo_root / "site" / "data.json"
        index = build_site.write_site_data(reports_dir, site_data_path)
        print(f"Updated site data: {site_data_path} ({len(index['snapshots'])} snapshots)")
        if not args.no_send:
            sync_report_to_git(repo_root, [Path(args.json_file), *rendered_paths, site_data_path], Path(args.json_file).stem)


if __name__ == "__main__":
    main()
