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


def compute_verdict(ipo: dict, is_closing: bool) -> dict:
    """Compute conservative APPLY / WATCH / SKIP verdict with 1-line reason & warning."""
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
            "APPLY": ("#34d399", "rgba(16,185,129,0.18)", "#10b981", "rgba(16,185,129,0.45)"),
            "WATCH": ("#facc15", "rgba(234,179,8,0.16)", "#eab308", "#263549"),
            "SKIP": ("#fb7185", "rgba(244,63,94,0.14)", "#f43f5e", "#263549"),
        }
        fg, bg, dot, border = styles[key]
        return {
            "key": key, "rank": rank, "fg": fg, "bg": bg, "dot": dot,
            "border": border, "dim": dim, "reason": reason, "warn": warn,
        }

    # 10 AM: never emit APPLY before institutional QIB bids arrive.
    if not is_closing:
        if gmp_mid < 3.0 or (is_sme and gmp_mid < 10.0):
            if min_val >= 100000:
                prefix = "0% GMP" if gmp_mid <= 0.1 else "Low GMP"
                return make("SKIP", 2, f"{prefix} · High {cap_tag}", warn="SME", dim=True)
            reason = "No GMP gain" if gmp_mid <= 0.1 else "Low GMP"
            return make("SKIP", 2, reason, warn="SME" if is_sme else "", dim=True)
        reason = "Strong early · 4 PM" if gmp_mid >= 6.0 else "Check at 4 PM"
        warn = f"High {cap_tag}" if min_val >= 100000 else ("Wide spread" if wide else "")
        return make("WATCH", 1, reason, warn=warn)

    # 4 PM Pre-Close: stricter SME vs Mainboard rules.
    if is_sme:
        if gmp_low >= 20.0 and sub_mid >= 5.0:
            return make("APPLY", 0, f"SME Sub {sub_mid:.1f}x", warn="Wide spread" if wide else "")
        if gmp_mid >= 10.0 and sub_mid >= 2.0:
            warn = f"High {cap_tag}" if min_val >= 100000 else "SME"
            return make("WATCH", 1, f"SME · low end {gmp_low:.1f}%", warn=warn)
        if min_val >= 100000:
            prefix = "0% GMP" if gmp_mid <= 0.1 else ("Thin sub" if gmp_mid >= 10.0 else "Low GMP")
            return make("SKIP", 2, f"{prefix} · High {cap_tag}", warn="SME", dim=True)
        return make("SKIP", 2, "Low SME safety", warn="SME", dim=True)

    # Mainboard 4 PM Pre-Close
    if gmp_low >= 5.0 and sub_mid >= 2.0 and (gmp_mid > 10.0 or (gmp_mid >= 6.0 and qib >= 2.0)):
        reason = f"Strong QIB {qib:.1f}x" if qib >= 2.0 else f"High GMP · Sub {sub_mid:.1f}x"
        return make("APPLY", 0, reason, warn="Wide spread" if wide else "")

    if gmp_mid >= 3.0:
        if gmp_low < 5.0 and qib >= 2.0:
            reason = f"QIB {qib:.1f}x · low {gmp_low:.1f}%"
        elif sub_mid < 2.0 and gmp_mid >= 6.0:
            reason = f"Thin sub {sub_mid:.1f}x"
        else:
            reason = f"QIB {qib:.1f}x · wait" if qib > 0 else "QIB N/A · wait"
        return make("WATCH", 1, reason, warn="Wide spread" if wide else "")

    reason = "No GMP gain" if gmp_mid <= 0.1 else "Low GMP"
    return make("SKIP", 2, reason, dim=True)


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


def format_extra_line(ipo: dict) -> str:
    """Build optional 1-line quality strip (Issue Size · Fresh % · P/E · Anchor)."""
    parts = []
    if ipo.get("issue_size"):
        parts.append(esc(ipo.get("issue_size")))
    if ipo.get("fresh_pct") not in (None, ""):
        fp = str(ipo.get("fresh_pct")).strip()
        if not fp.endswith("%"):
            fp = f"{fp}%"
        parts.append(f"Fresh {esc(fp)}")
    if ipo.get("pe_ratio"):
        pe = str(ipo.get("pe_ratio")).strip()
        parts.append(esc(pe) if pe.lower().startswith("p/e") else f"P/E {esc(pe)}")
    if ipo.get("anchor_summary"):
        a = str(ipo.get("anchor_summary")).strip()
        alow = a.lower()
        if alow.startswith("strong"):
            parts.append(f'Anchor: <span class="anc-strong">{esc(a)}</span>')
        elif alow.startswith("weak"):
            parts.append(f'Anchor: <span class="anc-weak">{esc(a)}</span>')
        elif alow.startswith("mixed"):
            parts.append(f'Anchor: <span class="anc-mixed">{esc(a)}</span>')
        else:
            parts.append(f"Anchor: {esc(a)}")
    return " · ".join(parts)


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


def render_html(data: dict) -> str:
    """Render mobile-first 390px Dark Signal Board with APPLY/WATCH/SKIP verdicts."""
    mode = (data.get("mode") or "all").lower()
    is_closing = mode == "closing"
    raw_ipos = data.get("ipos", [])
    ipos = [i for i in raw_ipos if i.get("closing_today")] if is_closing else raw_ipos
    closing_n = sum(1 for i in raw_ipos if i.get("closing_today"))

    enriched = [(i, compute_verdict(i, is_closing)) for i in ipos]
    enriched.sort(key=lambda pair: pair[1]["rank"])
    counts = {
        "APPLY": sum(1 for _, v in enriched if v["key"] == "APPLY"),
        "WATCH": sum(1 for _, v in enriched if v["key"] == "WATCH"),
        "SKIP": sum(1 for _, v in enriched if v["key"] == "SKIP"),
    }

    time_label = esc(data.get("time_label") or ("4:00 PM IST" if is_closing else "10:00 AM IST"))
    date_label = esc(data.get("date_label", ""))
    kicker_cls = "kicker urgent" if is_closing else "kicker"
    title = data.get("title") or ("Pre-Close Decision" if is_closing else "Morning Watch")
    empty_msg = "No IPOs closing today." if is_closing else "No open IPOs today."
    footer_right = "Check UPI cutoff ~4:30 PM" if is_closing else "GMP unofficial"

    summary_html = f"""
  <div class="summary">
    <div class="sum-box sum-apply"><span class="sum-n tabular">{counts['APPLY']}</span><span class="sum-l">APPLY</span></div>
    <div class="sum-box sum-watch"><span class="sum-n tabular">{counts['WATCH']}</span><span class="sum-l">WATCH</span></div>
    <div class="sum-box sum-skip"><span class="sum-n tabular">{counts['SKIP']}</span><span class="sum-l">SKIP</span></div>
  </div>""" if enriched else ""

    cards = []
    if not enriched:
        cards.append(f'<div class="empty">{empty_msg}</div>')
    else:
        for i, v in enriched:
            bar_w = sub_bar_width(i.get("sub_total"))
            warn_html = f'<span class="warn-tag">{esc(v["warn"])}</span>' if v["warn"] else ""
            dim_cls = " card-dim" if v["dim"] else ""

            if is_closing:
                band = esc(i.get("band")) if i.get("band") else ""
                est_l = esc(i.get("est_listing")) if i.get("est_listing") else ""
                band_txt = f"{band} → {est_l}" if (band and est_l) else (band or est_l)
                parts = [f'Min <strong>{esc(i.get("min_invest"))}</strong>']
                if band_txt:
                    parts.append(band_txt)
                if i.get("listing_date"):
                    parts.append(f'Lists {esc(i.get("listing_date"))}')
                bd_html = ""
                extra_html = ""
                if v["key"] in ("APPLY", "WATCH") and i.get("sub_breakdown"):
                    bd_txt = esc(i.get("sub_breakdown"))
                    odds_txt = format_retail_odds(i.get("sub_breakdown"))
                    if odds_txt:
                        bd_txt = f'{bd_txt} · <span class="odds-tag">{esc(odds_txt)}</span>'
                    bd_html = f'<div class="detail-sub">{bd_txt}</div>'
                extra_txt = format_extra_line(i)
                if extra_txt:
                    extra_html = f'<div class="detail-extra">{extra_txt}</div>'
                detail_html = f'<div class="detail"><div>{" · ".join(parts)}</div>{bd_html}{extra_html}</div>'
            else:
                close_txt = ""
                if i.get("closing_today"):
                    close_txt = ' · <span class="close-today">Today</span>'
                elif i.get("close_date"):
                    close_txt = f' · {esc(i.get("close_date"))}'
                detail_html = f'<div class="detail-am">{esc(i.get("category") or "")} · Min <strong>{esc(i.get("min_invest"))}</strong>{close_txt}</div>'

            trend_html = format_trend(i.get("gmp_trend"))
            cards.append(
                f"""
        <div class="card{dim_cls}" style="border-color:{v['border']}; border-left: 5px solid {v['dot']};">
          <div class="top-row">
            <div class="left-col">
              <div class="name">{esc(i.get("name"))}</div>
              <div class="badge-row">
                <span class="badge" style="color:{v['fg']}; background:{v['bg']};">{v['key']}</span>
                <span class="reason">{esc(v['reason'])}</span>
                {warn_html}
              </div>
            </div>
            <div class="right-col">
              <div class="hero-profit tabular" style="color:{v['fg']};">{esc(i.get("est_profit"))}</div>
              <div class="hero-lbl">EST. PROFIT</div>
            </div>
          </div>
          <div class="stat-row">
            <span class="stat">GMP <strong class="tabular">{esc(i.get("gmp_pct"))}</strong> ({esc(i.get("gmp"))}){trend_html}</span>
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
  .sum-apply {{ background: rgba(16,185,129,0.12); border: 1px solid rgba(16,185,129,0.3); color: #34d399; }}
  .sum-apply .sum-l {{ color: #a7f3d0; }}
  .sum-watch {{ background: rgba(234,179,8,0.11); border: 1px solid rgba(234,179,8,0.28); color: #facc15; }}
  .sum-watch .sum-l {{ color: #fef08a; }}
  .sum-skip {{ background: rgba(244,63,94,0.10); border: 1px solid rgba(244,63,94,0.24); color: #fb7185; }}
  .sum-skip .sum-l {{ color: #fecdd3; }}
  .stack {{ display: flex; flex-direction: column; gap: 9px; }}
  .card {{
    background: #16202e;
    border-radius: 14px;
    border: 1px solid #263549;
    padding: 13px 14px;
  }}
  .card-dim {{ opacity: 0.58; }}
  .empty {{
    background: #16202e;
    border-radius: 14px;
    border: 1px solid #263549;
    padding: 28px 16px;
    text-align: center;
    font-size: 13px;
    color: #94a3b8;
  }}
  .top-row {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 8px;
  }}
  .left-col {{ min-width: 0; }}
  .right-col {{ text-align: right; flex-shrink: 0; }}
  .name {{
    font-size: 15.5px;
    font-weight: 800;
    color: #f8fafc;
    line-height: 1.2;
  }}
  .badge-row {{
    display: flex;
    align-items: center;
    gap: 5px;
    flex-wrap: wrap;
    margin-top: 5px;
  }}
  .badge {{
    font-size: 10.5px;
    font-weight: 900;
    letter-spacing: 0.4px;
    padding: 2px 8px;
    border-radius: 6px;
  }}
  .reason {{ font-size: 11px; font-weight: 600; color: #cbd5e1; }}
  .warn-tag {{
    font-size: 10px;
    font-weight: 700;
    color: #fbbf24;
    background: rgba(251,191,36,0.12);
    padding: 1px 6px;
    border-radius: 5px;
  }}
  .hero-profit {{ font-size: 18px; font-weight: 900; line-height: 1.1; }}
  .hero-lbl {{ font-size: 10px; font-weight: 600; color: #94a3b8; margin-top: 2px; }}
  .stat-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 10px;
    font-size: 11.5px;
  }}
  .stat {{ color: #94a3b8; }}
  .stat strong {{ color: #f8fafc; }}
  .bar-track {{
    height: 5px;
    border-radius: 99px;
    background: #263549;
    margin-top: 5px;
    overflow: hidden;
  }}
  .bar-fill {{
    height: 100%;
    border-radius: 99px;
  }}
  .detail {{
    margin-top: 8px;
    padding-top: 7px;
    border-top: 1px solid #263549;
    font-size: 11px;
    color: #94a3b8;
    line-height: 1.4;
  }}
  .detail strong, .detail-am strong {{ color: #cbd5e1; }}
  .detail-sub {{ color: #cbd5e1; margin-top: 2px; font-size: 10.5px; }}
  .odds-tag {{ color: #38bdf8; font-weight: 700; }}
  .detail-extra {{ color: #94a3b8; margin-top: 3px; font-size: 10px; }}
  .anc-strong {{ color: #34d399; font-weight: 700; }}
  .anc-mixed {{ color: #fbbf24; font-weight: 700; }}
  .anc-weak {{ color: #fb7185; font-weight: 700; }}
  .trend-up {{ color: #34d399; font-weight: 800; }}
  .trend-dn {{ color: #fb7185; font-weight: 800; }}
  .trend-fl {{ color: #94a3b8; font-weight: 700; }}
  .detail-am {{
    margin-top: 6px;
    font-size: 10.5px;
    color: #94a3b8;
  }}
  .close-today {{ color: #fb7185; font-weight: 700; }}
  .ftr {{
    margin-top: 12px;
    display: flex;
    justify-content: space-between;
    font-size: 10.5px;
    color: #64748b;
  }}
</style>
</head>
<body>
  <div class="hdr">
    <div>
      <div class="{kicker_cls}">{time_label} · {date_label}</div>
      <div class="title">{esc(title)}</div>
    </div>
    <div class="count-chip">
      <div class="cc-v tabular">{closing_n}</div>
      <div class="cc-l">CLOSING</div>
    </div>
  </div>
  {summary_html}
  <div class="stack">{''.join(cards)}</div>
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
            icon = "🟢" if v["key"] == "APPLY" else "🟡" if v["key"] == "WATCH" else "🔴"
            suffix = " · Closes TODAY" if (not is_closing and i.get("closing_today")) else ""
            lines.append(f"{icon} [{v['key']}] {i['name']} — GMP {i['gmp']} ({i['gmp_pct']}) · Sub {i['sub_total']}{suffix}")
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
    raw_ipos = data.get("ipos", [])
    shown = [i for i in raw_ipos if i.get("closing_today")] if mode == "closing" else raw_ipos
    width = 390
    if mode == "closing":
        extra_rows = sum(1 for i in shown if format_extra_line(i))
        height = 156 + max(1, len(shown)) * 170 + extra_rows * 18
    else:
        height = 152 + max(1, len(shown)) * 150

    chrome = find_chrome()
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(render_html(data))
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

    print(f"Rendered: {out_path}")
    if not args.no_send:
        caption = build_caption(data)
        send_telegram_photo(str(out_path), caption)
        print("Telegram sendPhoto: OK")


if __name__ == "__main__":
    main()
