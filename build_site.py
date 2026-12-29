#!/usr/bin/env python3
"""Build site/data.json from reports/*.json for the IPO-Watcher web dashboard.

Reuses render_and_send.py verdict and metric parsers so the website and
Telegram PNG cards always share one source of truth.

Usage:
  python3 build_site.py [--reports reports] [--out site/data.json]
"""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import render_and_send as rs

REPORT_ID_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:-(am|pm))?\.json$")


def parse_report_id(filename: str) -> tuple[str, str] | None:
    """Parse (YYYY-MM-DD, 'am'|'pm') from a report JSON filename, or None."""
    m = REPORT_ID_RE.match(filename)
    if not m:
        return None
    date_str, slot = m.group(1), m.group(2) or "pm"
    return date_str, slot


def _normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _enrich_ipo(ipo: dict, is_closing: bool) -> dict:
    verdict_info = rs.compute_verdict(ipo, is_closing)
    conf_info = rs.compute_gmp_confidence(ipo)
    gmp_nums = rs.parse_numbers(ipo.get("gmp_pct"))
    gmp_mid = round(sum(gmp_nums) / len(gmp_nums), 2) if gmp_nums else 0.0
    gmp_low = round(min(gmp_nums), 2) if gmp_nums else 0.0
    gmp_high = round(max(gmp_nums), 2) if gmp_nums else 0.0
    sub_total_num = round(rs.parse_gmp_pct(ipo.get("sub_total")), 2)
    qib_num = round(rs.parse_qib(ipo.get("sub_breakdown")), 2)
    min_invest_num = round(rs.parse_rupees(ipo.get("min_invest")), 2)
    is_sme = min_invest_num >= 100000 or "sme" in str(ipo.get("category") or "").lower()

    enriched = dict(ipo)
    enriched.update({
        "verdict": verdict_info["key"],
        "verdict_rank": verdict_info["rank"],
        "verdict_reason": verdict_info["reason"],
        "verdict_warn": verdict_info["warn"],
        "gmp_pct_num": gmp_mid,
        "gmp_pct_low": gmp_low,
        "gmp_pct_high": gmp_high,
        "gmp_wide_spread": rs.has_wide_spread(ipo.get("gmp_pct")),
        "gmp_confidence": conf_info["level"],
        "gmp_confidence_label": conf_info["label"],
        "gmp_sources_count": conf_info["sources_count"],
        "sub_total_num": sub_total_num,
        "qib_num": qib_num,
        "min_invest_num": min_invest_num,
        "is_sme": is_sme,
        "retail_odds": rs.format_retail_odds(ipo.get("sub_breakdown")),
    })
    return enriched


def build_index(reports_dir: Path) -> dict:
    """Read all dated JSON reports and produce snapshots + cross-day IPO history."""
    parsed_files = []
    if reports_dir.is_dir():
        for path in reports_dir.glob("*.json"):
            parsed = parse_report_id(path.name)
            if parsed is not None:
                date_str, slot = parsed
                parsed_files.append((date_str, 0 if slot == "am" else 1, slot, path))

    # Chronological order for building IPO history
    parsed_files.sort(key=lambda item: (item[0], item[1]))

    snapshots_chrono = []
    history_map: dict[str, dict] = {}

    for date_str, _slot_ord, slot, path in parsed_files:
        raw = json.loads(path.read_text(encoding="utf-8"))
        mode = (raw.get("mode") or ("closing" if slot == "pm" else "all")).lower()
        is_closing = mode == "closing"
        snap_id = path.stem

        ipos = [_enrich_ipo(i, is_closing) for i in (raw.get("ipos") or [])]
        ipos.sort(key=lambda x: (x["verdict_rank"], -x["gmp_pct_num"], x.get("name", "")))
        listings_today = raw.get("listings_today") or []

        snapshot = {
            "id": snap_id,
            "date": date_str,
            "slot": slot,
            "mode": mode,
            "date_label": raw.get("date_label") or date_str,
            "time_label": raw.get("time_label") or ("9:00 AM IST" if slot == "am" else "3:00 PM IST"),
            "sources": raw.get("sources") or "",
            "counts": {
                "total": len(ipos),
                "strong": sum(1 for i in ipos if i["verdict"] == "STRONG"),
                "neutral": sum(1 for i in ipos if i["verdict"] == "NEUTRAL"),
                "weak": sum(1 for i in ipos if i["verdict"] == "WEAK"),
                "closing_today": sum(1 for i in ipos if i.get("closing_today")),
                "listings_today": len(listings_today),
            },
            "ipos": ipos,
            "listings_today": listings_today,
        }
        snapshots_chrono.append(snapshot)

        for ipo in ipos:
            key = _normalize_name(ipo.get("name", ""))
            if not key:
                continue
            entry = history_map.setdefault(key, {
                "key": key,
                "name": ipo.get("name", ""),
                "category": ipo.get("category", ""),
                "is_sme": ipo["is_sme"],
                "close_date": ipo.get("close_date", ""),
                "listing_date": ipo.get("listing_date", ""),
                "band": ipo.get("band", ""),
                "min_invest": ipo.get("min_invest", ""),
                "lot_note": ipo.get("lot_note", ""),
                "points": [],
            })
            entry["category"] = ipo.get("category") or entry["category"]
            entry["close_date"] = ipo.get("close_date") or entry["close_date"]
            entry["listing_date"] = ipo.get("listing_date") or entry["listing_date"]
            entry["band"] = ipo.get("band") or entry["band"]
            entry["min_invest"] = ipo.get("min_invest") or entry["min_invest"]
            entry["lot_note"] = ipo.get("lot_note") or entry["lot_note"]
            entry["points"].append({
                "snapshot_id": snap_id,
                "date": date_str,
                "slot": slot,
                "date_label": snapshot["date_label"],
                "time_label": snapshot["time_label"],
                "gmp": ipo.get("gmp", "N/A"),
                "gmp_pct": ipo.get("gmp_pct", "N/A"),
                "gmp_pct_num": ipo["gmp_pct_num"],
                "sub_total": ipo.get("sub_total", "N/A"),
                "sub_total_num": ipo["sub_total_num"],
                "sub_breakdown": ipo.get("sub_breakdown", ""),
                "verdict": ipo["verdict"],
                "verdict_reason": ipo["verdict_reason"],
                "closing_today": bool(ipo.get("closing_today")),
            })

    history = []
    for entry in history_map.values():
        pts = entry["points"]
        first_gmp = pts[0]["gmp_pct_num"]
        latest = pts[-1]
        entry["latest_date"] = latest["date"]
        entry["latest_snapshot_id"] = latest["snapshot_id"]
        entry["latest_verdict"] = latest["verdict"]
        entry["latest_gmp_pct"] = latest["gmp_pct"]
        entry["latest_gmp_pct_num"] = latest["gmp_pct_num"]
        entry["latest_sub_total"] = latest["sub_total"]
        entry["latest_sub_total_num"] = latest["sub_total_num"]
        entry["gmp_delta"] = round(latest["gmp_pct_num"] - first_gmp, 2)
        history.append(entry)

    history.sort(key=lambda h: (h["latest_date"], h["latest_gmp_pct_num"]), reverse=True)
    snapshots_newest = list(reversed(snapshots_chrono))

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "snapshots": snapshots_newest,
        "history": history,
    }


def write_site_data(reports_dir: Path, out_path: Path) -> dict:
    index = build_index(reports_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return index


def main():
    ap = argparse.ArgumentParser(description="Build site/data.json from reports/*.json")
    ap.add_argument("--reports", default="reports", help="Reports directory containing dated JSON files")
    ap.add_argument("--out", default="site/data.json", help="Output JSON path for the static site")
    args = ap.parse_args()

    index = write_site_data(Path(args.reports), Path(args.out))
    print(f"Built {args.out}: {len(index['snapshots'])} snapshots, {len(index['history'])} IPOs tracked")


if __name__ == "__main__":
    main()
