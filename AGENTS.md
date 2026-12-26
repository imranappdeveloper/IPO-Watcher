# IPO-Watcher Agent Rules

- Whenever you change `render_and_send.py`'s JSON schema, verdict rules, or required data fields, **also update both scheduler prompts** in the same task:
  - `~/.gemini/config/sidecars/daily-ipo-morning-watch/sidecar.json` (10:00 AM IST)
  - `~/.gemini/config/sidecars/daily-ipo-gmp-watch/sidecar.json` (4:00 PM IST)
- Never edit `~/.gemini/config/config.json` or enable/disable sidecars yourself.
