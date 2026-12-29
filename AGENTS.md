# IPO-Watcher Agent Rules

- Whenever you change `render_and_send.py`'s template, badges, JSON schema, verdict rules, or required data fields, **keep the PNG renderer, website (`build_site.py` + `site/`), and both scheduler prompts in sync** in the same task:
  - `~/.gemini/config/sidecars/daily-ipo-morning-watch/sidecar.json` (9:00 AM IST)
  - `~/.gemini/config/sidecars/daily-ipo-gmp-watch/sidecar.json` (3:00 PM IST)
- Previews must always be rendered with the real `render_and_send.py` template (never hand-coded mockups).
- Never edit `~/.gemini/config/config.json` or enable/disable sidecars yourself.
