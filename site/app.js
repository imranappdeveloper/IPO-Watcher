(() => {
  const state = {
    data: null,
    tab: "snapshot",
    selectedDate: null,
    selectedSlot: null,
    filters: {
      category: "all",
      verdict: "all",
      status: "all",
      search: "",
    },
    sort: "verdict",
    historyFilter: {
      category: "all",
      search: "",
    },
  };

  const els = {
    tabSnapshot: document.getElementById("tab-snapshot"),
    tabHistory: document.getElementById("tab-history"),
    panelSnapshot: document.getElementById("panel-snapshot"),
    panelHistory: document.getElementById("panel-history"),
    dateSelect: document.getElementById("date-select"),
    slotAm: document.getElementById("slot-am"),
    slotPm: document.getElementById("slot-pm"),
    searchInput: document.getElementById("search-input"),
    sortSelect: document.getElementById("sort-select"),
    summaryBar: document.getElementById("summary-bar"),
    listHeading: document.getElementById("list-heading"),
    ipoList: document.getElementById("ipo-list"),
    toggleAllBtn: document.getElementById("toggle-all-btn"),
    clearFiltersBtn: document.getElementById("clear-filters-btn"),
    listingsSection: document.getElementById("listings-section"),
    listingsCount: document.getElementById("listings-count"),
    listingsList: document.getElementById("listings-list"),
    historySearch: document.getElementById("history-search"),
    historySummary: document.getElementById("history-summary"),
    historyList: document.getElementById("history-list"),
    historyClearBtn: document.getElementById("history-clear-btn"),
    historyToggleAll: document.getElementById("history-toggle-all"),
    footerSources: document.getElementById("footer-sources"),
    footerUpdated: document.getElementById("footer-updated"),
  };

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function gmpClass(num) {
    if (num > 0) return "pos";
    if (num < 0) return "neg";
    return "";
  }

  function getDatesMap() {
    const map = new Map();
    for (const snap of state.data?.snapshots || []) {
      if (!map.has(snap.date)) {
        map.set(snap.date, { date: snap.date, label: snap.date_label, slots: {} });
      }
      map.get(snap.date).slots[snap.slot] = snap;
    }
    return map;
  }

  function getCurrentSnapshot() {
    const map = getDatesMap();
    const day = map.get(state.selectedDate);
    if (!day) return null;
    return day.slots[state.selectedSlot] || day.slots.pm || day.slots.am || null;
  }

  function setTab(tab) {
    state.tab = tab;
    const isSnap = tab === "snapshot";
    els.tabSnapshot.classList.toggle("active", isSnap);
    els.tabSnapshot.setAttribute("aria-selected", String(isSnap));
    els.tabHistory.classList.toggle("active", !isSnap);
    els.tabHistory.setAttribute("aria-selected", String(!isSnap));
    els.panelSnapshot.hidden = !isSnap;
    els.panelHistory.hidden = isSnap;
    if (!isSnap) renderHistory();
  }

  function renderDateControls() {
    const map = getDatesMap();
    const dates = [...map.keys()];
    els.dateSelect.innerHTML = dates
      .map((d) => `<option value="${esc(d)}">${esc(map.get(d).label)}</option>`)
      .join("");
    if (state.selectedDate && map.has(state.selectedDate)) {
      els.dateSelect.value = state.selectedDate;
    }
    const day = map.get(state.selectedDate);
    const hasAm = Boolean(day?.slots.am);
    const hasPm = Boolean(day?.slots.pm);
    els.slotAm.disabled = !hasAm;
    els.slotPm.disabled = !hasPm;
    els.slotAm.classList.toggle("active", state.selectedSlot === "am");
    els.slotPm.classList.toggle("active", state.selectedSlot === "pm");
  }

  function hasActiveSnapshotFilters() {
    return (
      state.filters.category !== "all" ||
      state.filters.verdict !== "all" ||
      state.filters.status !== "all" ||
      state.filters.search.trim() !== "" ||
      state.sort !== "verdict"
    );
  }

  function hasActiveHistoryFilters() {
    return (
      state.historyFilter.category !== "all" ||
      state.historyFilter.search.trim() !== ""
    );
  }

  function clearSnapshotFilters() {
    state.filters = { category: "all", verdict: "all", status: "all", search: "" };
    state.sort = "verdict";
    els.searchInput.value = "";
    els.sortSelect.value = "verdict";
    document.querySelectorAll(".chip-group[data-filter]").forEach((group) => {
      group.querySelectorAll(".chip").forEach((c) => {
        c.classList.toggle("active", c.dataset.value === "all");
      });
    });
    renderSnapshot();
  }

  function clearHistoryFilters() {
    state.historyFilter = { category: "all", search: "" };
    els.historySearch.value = "";
    document.querySelectorAll(".chip-group[data-history-filter]").forEach((group) => {
      group.querySelectorAll(".chip").forEach((c) => {
        c.classList.toggle("active", c.dataset.value === "all");
      });
    });
    renderHistory();
  }

  const MONTHS = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
  function parseShortDate(label) {
    const m = String(label || "").trim().match(/^(\d{1,2})\s+([A-Za-z]{3})/);
    if (!m) return Number.MAX_SAFE_INTEGER;
    const month = MONTHS[m[2].toLowerCase()];
    if (month === undefined) return Number.MAX_SAFE_INTEGER;
    // Treat Jan/Feb dates during a Dec snapshot as next year
    const snapMonth = Number((state.selectedDate || "").split("-")[1] || 1) - 1;
    const yearOffset = snapMonth >= 10 && month <= 2 ? 1 : 0;
    return (yearOffset * 12 + month) * 32 + Number(m[1]);
  }

  function filterAndSortIpos(ipos) {
    const q = state.filters.search.trim().toLowerCase();
    const filtered = ipos.filter((ipo) => {
      if (state.filters.category === "mainboard" && ipo.is_sme) return false;
      if (state.filters.category === "sme" && !ipo.is_sme) return false;
      if (state.filters.verdict !== "all" && ipo.verdict !== state.filters.verdict) return false;
      if (state.filters.status === "closing" && !ipo.closing_today) return false;
      if (state.filters.status === "listing") return false;
      if (q && !String(ipo.name || "").toLowerCase().includes(q)) return false;
      return true;
    });

    filtered.sort((a, b) => {
      switch (state.sort) {
        case "gmp_desc":
          return b.gmp_pct_num - a.gmp_pct_num;
        case "sub_desc":
          return b.sub_total_num - a.sub_total_num;
        case "min_asc":
          return (a.min_invest_num || Infinity) - (b.min_invest_num || Infinity);
        case "close_asc":
          return parseShortDate(a.close_date) - parseShortDate(b.close_date);
        default:
          return a.verdict_rank - b.verdict_rank || b.gmp_pct_num - a.gmp_pct_num;
      }
    });
    return filtered;
  }

  function hasVal(v) {
    if (v === null || v === undefined) return false;
    const s = String(v).trim();
    return s !== "" && s.toLowerCase() !== "n/a";
  }

  function formatTrendArrow(trend) {
    const t = String(trend || "").trim().toLowerCase();
    if (t === "up" || t === "rising") return " ↑";
    if (t === "down" || t === "falling") return " ↓";
    if (t === "flat" || t === "stable") return " →";
    return "";
  }

  function parseNums(val) {
    const s = String(val ?? "").replace(/,/g, "").replace(/−/g, "-");
    const matches = s.match(/-?\d+(?:\.\d+)?/g);
    if (!matches) return [];
    const nums = matches.map(Number);
    if (nums.length >= 2 && nums[0] < 0 && nums[1] > 0 && s.trimStart().startsWith("+")) {
      nums[1] = Math.abs(nums[1]);
    }
    return nums;
  }

  function formatAvgRange(val, { prefix = "", suffix = "", signed = false, decimals = 1, inr = false } = {}) {
    const raw = String(val ?? "").trim();
    if (!raw || raw.toLowerCase() === "n/a") return { primary: "N/A", caption: "" };
    const nums = parseNums(raw);
    if (nums.length < 2) return { primary: raw, caption: "" };
    const avg = (nums[0] + nums[1]) / 2;
    const isInt = Math.abs(avg - Math.round(avg)) < 0.05;
    const fmt = inr
      ? `₹${Math.round(avg).toLocaleString("en-IN")}`
      : isInt && decimals === 0
        ? String(Math.round(avg))
        : avg.toFixed(decimals).replace(/\.0$/, "");
    const sign = signed && avg > 0 && !fmt.startsWith("+") ? "+" : "";
    return {
      primary: `${prefix}${sign}${fmt}${suffix}`,
      caption: raw,
    };
  }

  function renderIpoCard(ipo) {
    const peVal = hasVal(ipo.pe_ratio) ? ipo.pe_ratio : ipo.pe;
    const peHtml = hasVal(peVal) && hasVal(ipo.industry_pe)
      ? `<div class="detail-cell"><div class="dl">P/E vs Industry</div><div class="dv tabular">${esc(peVal)}</div><div class="ds">Sector: ${esc(ipo.industry_pe)}</div></div>`
      : "";
    const anchorVal = hasVal(ipo.anchor_summary) ? ipo.anchor_summary : ipo.anchor;
    const anchorHtml = hasVal(anchorVal)
      ? `<div class="detail-cell"><div class="dl">Anchor Book</div><div class="dv">${esc(anchorVal)}</div></div>`
      : "";
    const issueParts = [];
    if (hasVal(ipo.issue_size)) issueParts.push(esc(ipo.issue_size));
    const freshVal = hasVal(ipo.fresh_pct) ? String(ipo.fresh_pct).trim() : "";
    const issueHtml = issueParts.length || freshVal
      ? `<div class="detail-cell"><div class="dl">Issue Size / Fresh</div><div class="dv tabular">${issueParts.length ? issueParts.join(" · ") : "—"}</div><div class="ds">${freshVal ? `Fresh: ${esc(freshVal.includes("%") ? freshVal : `${freshVal}%`)}` : ""}</div></div>`
      : "";
    const trendArrow = formatTrendArrow(ipo.gmp_trend);
    const gmpPctAvg = formatAvgRange(ipo.gmp_pct, { suffix: "%", signed: true, decimals: 1 });
    const gmpRsAvg = formatAvgRange(ipo.gmp, { inr: true, decimals: 0 });
    const estListAvg = formatAvgRange(ipo.est_listing, { prefix: "~", inr: true, decimals: 0 });
    const profitAvg = formatAvgRange(ipo.est_profit, { prefix: "~", inr: true, decimals: 0 });
    const subAvg = formatAvgRange(ipo.sub_total, { suffix: "x", decimals: 1 });
    const warnHtml = ipo.verdict_warn
      ? `<span class="warn">⚠ ${esc(ipo.verdict_warn)}</span>`
      : "";
    const confLevel = String(ipo.gmp_confidence || "MED").toUpperCase();
    const confCls = confLevel === "HIGH" ? "c-high" : confLevel === "LOW" ? "c-low" : "c-med";
    const confLabel = ipo.gmp_confidence_label || confLevel;
    const confPillHtml = `<span class="conf-pill ${confCls}">${esc(confLabel)}</span>`;
    const oddsHtml = ipo.retail_odds
      ? `<div class="ds">${esc(ipo.retail_odds)}</div>`
      : "";

    return `
      <details class="ipo-card" data-verdict="${esc(ipo.verdict)}">
        <summary>
          <div class="ipo-head">
            <div class="ipo-name">${esc(ipo.name)}</div>
            <div class="ipo-sub">
              <span class="tag">${esc(ipo.category)}</span>
              ${ipo.closing_today ? `<span class="tag closing">Closing Today</span>` : ""}
              <span>Closes ${esc(ipo.close_date || "TBA")}</span>
            </div>
          </div>
          <span class="badge ${esc(ipo.verdict)}">${esc(ipo.verdict)}</span>
          <div class="metric m-gmp">
            <div class="m-label">GMP</div>
            <div class="m-val tabular ${gmpClass(ipo.gmp_pct_num)}"><span>${esc(gmpPctAvg.primary)}${trendArrow}</span> ${confPillHtml}</div>
            ${gmpPctAvg.caption ? `<div class="ds tabular">${esc(gmpPctAvg.caption)}</div>` : ""}
          </div>
          <div class="metric m-sub">
            <div class="m-label">Sub</div>
            <div class="m-val tabular">${esc(subAvg.primary)}</div>
            ${subAvg.caption ? `<div class="ds tabular">${esc(subAvg.caption)}</div>` : ""}
          </div>
          <div class="metric m-min">
            <div class="m-label">Min Invest</div>
            <div class="m-val tabular">${esc(ipo.min_invest || "N/A")}</div>
          </div>
          <span class="chevron" aria-hidden="true">▾</span>
        </summary>
        <div class="card-body">
          <div class="reason-box">
            <strong>${esc(ipo.verdict)}:</strong> ${esc(ipo.verdict_reason || "—")}
            ${warnHtml}
          </div>
          <div class="detail-grid">
            <div class="detail-cell">
              <div class="dl">Price Band</div>
              <div class="dv tabular">${esc(ipo.band || "N/A")}</div>
              <div class="ds">${esc(ipo.lot_note || "")}</div>
            </div>
            <div class="detail-cell">
              <div class="dl">GMP / Est. Listing</div>
              <div class="dv tabular ${gmpClass(ipo.gmp_pct_num)}">${esc(gmpRsAvg.primary)} (${esc(gmpPctAvg.primary)}${trendArrow}) ${confPillHtml}</div>
              ${gmpRsAvg.caption || gmpPctAvg.caption ? `<div class="ds tabular">Range: ${esc(gmpRsAvg.caption || ipo.gmp)} · ${esc(gmpPctAvg.caption || ipo.gmp_pct)}</div>` : ""}
              <div class="ds">Est. listing: ${esc(estListAvg.primary)}${estListAvg.caption ? ` (${esc(estListAvg.caption)})` : ""}</div>
            </div>
            <div class="detail-cell">
              <div class="dl">Min Invest / Profit</div>
              <div class="dv tabular">${esc(ipo.min_invest || "N/A")}</div>
              <div class="ds">Est. profit: ${esc(profitAvg.primary)}${profitAvg.caption ? ` (${esc(profitAvg.caption)})` : ""}</div>
            </div>
            <div class="detail-cell">
              <div class="dl">Subscription</div>
              <div class="dv tabular">${esc(subAvg.primary)}${subAvg.caption ? ` <span class="ds">(${esc(subAvg.caption)})</span>` : ""}</div>
              <div class="ds">${esc(ipo.sub_breakdown || "N/A")}</div>
              ${oddsHtml}
            </div>
            <div class="detail-cell">
              <div class="dl">Listing Date</div>
              <div class="dv tabular">${esc(ipo.listing_date || "TBA")}</div>
              <div class="ds">Close: ${esc(ipo.close_date || "TBA")}</div>
            </div>
            ${issueHtml}
            ${anchorHtml}
            ${peHtml}
          </div>
          <div class="card-actions">
            <button type="button" class="ghost-btn view-history-btn" data-name="${esc(ipo.name)}">View cross-day trend →</button>
          </div>
        </div>
      </details>
    `;
  }

  function renderSnapshot() {
    renderDateControls();
    const snap = getCurrentSnapshot();
    if (!snap) {
      els.summaryBar.innerHTML = "";
      els.ipoList.innerHTML = `<div class="empty-state">No snapshot data found yet. Run <code>python3 build_site.py</code>.</div>`;
      els.listingsSection.hidden = true;
      return;
    }

    const c = snap.counts;
    els.summaryBar.innerHTML = `
      <span class="stat-pill"><strong>${c.total}</strong> Total</span>
      <span class="stat-pill strong"><strong>${c.strong}</strong> STRONG</span>
      <span class="stat-pill neutral"><strong>${c.neutral}</strong> NEUTRAL</span>
      <span class="stat-pill weak"><strong>${c.weak}</strong> WEAK</span>
      <span class="stat-pill"><strong>${c.closing_today}</strong> Closing Today</span>
      ${c.listings_today ? `<span class="stat-pill"><strong>${c.listings_today}</strong> Listing Today</span>` : ""}
    `;

    els.listHeading.textContent = `${snap.date_label} · ${snap.time_label}`;
    els.footerSources.textContent = snap.sources ? `Sources: ${snap.sources}` : "Sources: —";

    els.clearFiltersBtn.hidden = !hasActiveSnapshotFilters();

    const showOnlyListings = state.filters.status === "listing";
    const shownIpos = showOnlyListings ? [] : filterAndSortIpos(snap.ipos);

    if (showOnlyListings) {
      els.ipoList.innerHTML = `<div class="empty-state">Showing <strong>Listing Today</strong> below.<div><button type="button" class="clear-btn inline-clear-btn">Clear filters</button></div></div>`;
    } else if (!shownIpos.length) {
      els.ipoList.innerHTML = `<div class="empty-state">No IPOs match these filters.<div><button type="button" class="clear-btn inline-clear-btn">Clear filters</button></div></div>`;
    } else {
      els.ipoList.innerHTML = shownIpos.map(renderIpoCard).join("");
    }
    syncToggleBtn(els.ipoList, els.toggleAllBtn);

    const q = state.filters.search.trim().toLowerCase();
    const listings = (snap.listings_today || []).filter((item) => {
      const isSme = String(item.category || "").toLowerCase().includes("sme");
      if (state.filters.category === "mainboard" && isSme) return false;
      if (state.filters.category === "sme" && !isSme) return false;
      if (q && !String(item.name || "").toLowerCase().includes(q)) return false;
      return state.filters.status === "all" || state.filters.status === "listing";
    });

    if (listings.length) {
      els.listingsSection.hidden = false;
      els.listingsCount.textContent = `${listings.length} listing`;
      els.listingsList.innerHTML = listings
        .map((item) => {
          const gmpPctAvg = formatAvgRange(item.gmp_pct, { suffix: "%", signed: true, decimals: 1 });
          const gmpRsAvg = formatAvgRange(item.gmp, { inr: true, decimals: 0 });
          const estListAvg = formatAvgRange(item.est_listing, { prefix: "~", inr: true, decimals: 0 });
          const profitAvg = formatAvgRange(item.est_profit, { prefix: "~", inr: true, decimals: 0 });
          const lotTxt = hasVal(item.lot_size)
            ? (String(item.lot_size).toLowerCase().includes("/lot") ? item.lot_size : `${item.lot_size}/lot`)
            : "";
          const subTag = hasVal(item.sub_total) ? `<span class="tag">Sub ${esc(item.sub_total)}</span>` : "";
          return `
          <div class="listing-card">
            <div class="ipo-head">
              <div class="ipo-name">${esc(item.name)}</div>
              <div class="ipo-sub">
                <span class="tag">${esc(item.category || "")}</span>
                ${subTag}
                <span>${esc(item.exchange || "")}</span>
              </div>
            </div>
            <div class="listing-metrics">
              <div class="metric">
                <div class="m-label">Issue → Est.</div>
                <div class="m-val tabular">${esc(item.issue_price || "N/A")} → ${esc(estListAvg.primary)}</div>
                ${estListAvg.caption ? `<div class="ds tabular">${esc(estListAvg.caption)}</div>` : ""}
              </div>
              <div class="metric">
                <div class="m-label">GMP</div>
                <div class="m-val tabular pos">${esc(gmpPctAvg.primary)}</div>
                <div class="ds tabular">${esc(gmpRsAvg.primary)}${gmpPctAvg.caption ? ` · ${esc(gmpPctAvg.caption)}` : ""}</div>
                ${gmpRsAvg.caption ? `<div class="ds tabular">${esc(gmpRsAvg.caption)}/sh</div>` : ""}
              </div>
              <div class="metric">
                <div class="m-label">Est. Profit</div>
                <div class="m-val tabular">${esc(profitAvg.primary)}</div>
                ${profitAvg.caption ? `<div class="ds tabular">${esc(profitAvg.caption)}</div>` : (lotTxt ? `<div class="ds">${esc(lotTxt)}</div>` : "")}
              </div>
            </div>
          </div>
        `;
        })
        .join("");
    } else {
      els.listingsSection.hidden = true;
    }
  }

  function renderSparkline(points) {
    if (points.length < 2) return "";
    const vals = points.map((p) => p.gmp_pct_num);
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const range = max - min || 1;
    const coords = vals.map((v, i) => {
      const x = (i / (vals.length - 1)) * 82 + 2;
      const y = 22 - ((v - min) / range) * 18;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const color = vals[vals.length - 1] >= vals[0] ? "#34d399" : "#f87171";
    return `<svg class="sparkline" viewBox="0 0 86 26" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${coords.join(" ")}" /></svg>`;
  }

  function renderHistory() {
    const q = state.historyFilter.search.trim().toLowerCase();
    const list = (state.data?.history || []).filter((item) => {
      if (state.historyFilter.category === "mainboard" && item.is_sme) return false;
      if (state.historyFilter.category === "sme" && !item.is_sme) return false;
      if (q && !String(item.name || "").toLowerCase().includes(q)) return false;
      return true;
    });

    els.historySummary.innerHTML = `
      <span class="stat-pill"><strong>${list.length}</strong> Tracked IPOs</span>
      <span class="stat-pill"><strong>${state.data?.snapshots?.length || 0}</strong> Snapshots</span>
    `;

    els.historyClearBtn.hidden = !hasActiveHistoryFilters();

    if (!list.length) {
      els.historyList.innerHTML = `<div class="empty-state">No historical IPOs match this filter.<div><button type="button" class="clear-btn inline-history-clear-btn">Clear filters</button></div></div>`;
      return;
    }

    els.historyList.innerHTML = list
      .map((item) => {
        const deltaStr = item.points.length > 1
          ? `${item.gmp_delta >= 0 ? "+" : ""}${item.gmp_delta.toFixed(1)}%`
          : "1 run";
        const rows = item.points
          .map((p) => {
            const pGmpPct = formatAvgRange(p.gmp_pct, { suffix: "%", signed: true, decimals: 1 });
            const pGmpRs = formatAvgRange(p.gmp, { inr: true, decimals: 0 });
            const pSub = formatAvgRange(p.sub_total, { suffix: "x", decimals: 1 });
            return `
            <tr>
              <td class="tabular">${esc(p.date_label)} · ${esc(p.slot.toUpperCase())}</td>
              <td><span class="badge ${esc(p.verdict)}">${esc(p.verdict)}</span></td>
              <td class="tabular ${gmpClass(p.gmp_pct_num)}">${esc(pGmpRs.primary)} (${esc(pGmpPct.primary)})${pGmpPct.caption ? `<div class="ds">${esc(pGmpRs.caption || p.gmp)} · ${esc(pGmpPct.caption)}</div>` : ""}</td>
              <td class="tabular">${esc(pSub.primary)}${pSub.caption ? `<div class="ds">${esc(pSub.caption)}</div>` : ""}</td>
              <td>${esc(p.sub_breakdown || "—")}</td>
            </tr>
          `;
          })
          .join("");
        const latestAvg = formatAvgRange(item.latest_gmp_pct, { suffix: "%", signed: true, decimals: 1 });
        return `
          <details class="ipo-card history-card" data-verdict="${esc(item.latest_verdict)}" data-ipo-key="${esc(item.key)}">
            <summary>
              <div class="ipo-head">
                <div class="ipo-name">${esc(item.name)}</div>
                <div class="ipo-sub">
                  <span class="tag">${esc(item.category)}</span>
                  <span>${item.points.length} snapshot${item.points.length > 1 ? "s" : ""}</span>
                  <span>Last: ${esc(item.latest_date)}</span>
                </div>
              </div>
              <span class="badge ${esc(item.latest_verdict)}">${esc(item.latest_verdict)}</span>
              <div class="metric m-gmp">
                <div class="m-label">Latest GMP</div>
                <div class="m-val tabular ${gmpClass(item.latest_gmp_pct_num)}">${esc(latestAvg.primary)}</div>
                ${latestAvg.caption ? `<div class="ds tabular">${esc(latestAvg.caption)}</div>` : ""}
              </div>
              <div class="metric m-trend">
                <div class="m-label">Trend</div>
                <div class="m-val tabular ${item.points.length > 1 ? gmpClass(item.gmp_delta) : ""}">${esc(deltaStr)}</div>
              </div>
              <div class="m-spark">${renderSparkline(item.points)}</div>
              <span class="chevron" aria-hidden="true">▾</span>
            </summary>
            <div class="card-body">
              <div class="history-table-wrap" tabindex="0" role="region" aria-label="Snapshot history for ${esc(item.name)}">
                <table class="history-table">
                  <thead>
                    <tr>
                      <th>Snapshot</th>
                      <th>Verdict</th>
                      <th>GMP</th>
                      <th>Sub Total</th>
                      <th>Breakdown</th>
                    </tr>
                  </thead>
                  <tbody>${rows}</tbody>
                </table>
              </div>
            </div>
          </details>
        `;
      })
      .join("");
    syncToggleBtn(els.historyList, els.historyToggleAll);
  }

  function syncToggleBtn(container, btn) {
    const items = [...container.querySelectorAll("details.ipo-card")];
    const allOpen = items.length > 0 && items.every((d) => d.open);
    btn.setAttribute("aria-expanded", String(allOpen));
    btn.textContent = allOpen ? "Collapse all" : "Expand all";
    btn.disabled = items.length === 0;
  }

  function bindEvents() {
    els.tabSnapshot.addEventListener("click", () => setTab("snapshot"));
    els.tabHistory.addEventListener("click", () => setTab("history"));

    els.dateSelect.addEventListener("change", () => {
      state.selectedDate = els.dateSelect.value;
      const day = getDatesMap().get(state.selectedDate);
      if (day && !day.slots[state.selectedSlot]) {
        state.selectedSlot = day.slots.pm ? "pm" : "am";
      }
      renderSnapshot();
    });

    [els.slotAm, els.slotPm].forEach((btn) => {
      btn.addEventListener("click", () => {
        if (btn.disabled) return;
        state.selectedSlot = btn.dataset.slot;
        renderSnapshot();
      });
    });

    els.searchInput.addEventListener("input", () => {
      state.filters.search = els.searchInput.value;
      renderSnapshot();
    });

    els.sortSelect.addEventListener("change", () => {
      state.sort = els.sortSelect.value;
      renderSnapshot();
    });

    document.querySelectorAll(".chip-group[data-filter]").forEach((group) => {
      const key = group.dataset.filter;
      group.addEventListener("click", (e) => {
        const btn = e.target.closest(".chip");
        if (!btn) return;
        group.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
        btn.classList.add("active");
        state.filters[key] = btn.dataset.value;
        renderSnapshot();
      });
    });

    document.querySelectorAll(".chip-group[data-history-filter]").forEach((group) => {
      const key = group.dataset.historyFilter;
      group.addEventListener("click", (e) => {
        const btn = e.target.closest(".chip");
        if (!btn) return;
        group.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
        btn.classList.add("active");
        state.historyFilter[key] = btn.dataset.value;
        renderHistory();
      });
    });

    els.historySearch.addEventListener("input", () => {
      state.historyFilter.search = els.historySearch.value;
      renderHistory();
    });

    els.toggleAllBtn.addEventListener("click", () => {
      const items = [...els.ipoList.querySelectorAll("details.ipo-card")];
      const nextOpen = els.toggleAllBtn.getAttribute("aria-expanded") !== "true";
      items.forEach((d) => { d.open = nextOpen; });
      syncToggleBtn(els.ipoList, els.toggleAllBtn);
    });

    els.historyToggleAll.addEventListener("click", () => {
      const items = [...els.historyList.querySelectorAll("details.ipo-card")];
      const nextOpen = els.historyToggleAll.getAttribute("aria-expanded") !== "true";
      items.forEach((d) => { d.open = nextOpen; });
      syncToggleBtn(els.historyList, els.historyToggleAll);
    });

    els.ipoList.addEventListener("toggle", () => syncToggleBtn(els.ipoList, els.toggleAllBtn), true);
    els.historyList.addEventListener("toggle", () => syncToggleBtn(els.historyList, els.historyToggleAll), true);

    els.clearFiltersBtn.addEventListener("click", clearSnapshotFilters);
    els.historyClearBtn.addEventListener("click", clearHistoryFilters);

    els.ipoList.addEventListener("click", (e) => {
      if (e.target.closest(".inline-clear-btn")) {
        clearSnapshotFilters();
        return;
      }
      const btn = e.target.closest(".view-history-btn");
      if (!btn) return;
      const name = btn.dataset.name || "";
      state.historyFilter.search = name;
      els.historySearch.value = name;
      setTab("history");
      const first = els.historyList.querySelector("details.ipo-card");
      if (first) first.open = true;
    });

    els.historyList.addEventListener("click", (e) => {
      if (e.target.closest(".inline-history-clear-btn")) {
        clearHistoryFilters();
      }
    });
  }

  async function init() {
    bindEvents();
    try {
      const res = await fetch("data.json", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      state.data = await res.json();
      const firstSnap = state.data.snapshots?.[0];
      if (firstSnap) {
        state.selectedDate = firstSnap.date;
        state.selectedSlot = firstSnap.slot;
      }
      if (state.data.generated_at) {
        const dt = new Date(state.data.generated_at);
        els.footerUpdated.textContent = `Updated ${dt.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · GMP unofficial`;
      }
      renderSnapshot();
    } catch (err) {
      els.ipoList.innerHTML = `<div class="empty-state">Failed to load <code>data.json</code> (${esc(err.message)}). Serve this folder over HTTP.</div>`;
    }
  }

  init();
})();
