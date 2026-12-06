# Seerr Watch Auditor (`v1.1.0`)

Zero-dependency Python 3 CLI and daily systemd timer that audits Seerr media requests against Tautulli watch history and Radarr/Sonarr disk usage, warns requesters by email at Day 30 (2 weeks before removal), and posts interactive Keep/Purge review cards to Discord at Day 45 via [`seerr-discord-approver`](https://github.com/aol-/seerr-discord-approver).

## Features

- **Full Request Ledger:** Exports `request_log.json`, `request_log.csv`, `day30_warn_queue.json`, and `stale_review_queue.json` sorted by reclaimable GB.
- **Day-30 Email Warnings (`--warn-days 30 --send-day30-emails`):** Groups unwatched Day 30–44 items by requester email (via `SMTP_*` env/flags or Seerr's built-in Email agent) and notifies users they have 2 weeks before removal.
- **Day-45 Discord Keep/Purge Cards (`--bot-url`):** Posts interactive **Keep** / **Purge** cards to Discord via `seerr-discord-approver` with persistent state tracking (`state.json`).
- **Safe by Default:** Never auto-deletes media; requires explicit `delete <media_id> --confirm` or confirmed Discord Purge button click.
- **Zero Dependencies:** Uses only the Python 3 standard library.

## Usage

```bash
# Run scan with Day-30 emails and Day-45 interactive Discord cards
./seerr-watch-auditor --days 45 --warn-days 30 scan --send-day30-emails --bot-url http://127.0.0.1:8088 --max-daily-cards 5

# List stale items >= 20 GB
./seerr-watch-auditor list --min-gb 20

# Mark a media item as kept (excluded from future alerts)
./seerr-watch-auditor keep 1796

# Delete files via Radarr/Sonarr and clear Seerr entry
./seerr-watch-auditor delete 1796 --confirm
```

## License

GPL-3.0-or-later (see `LICENSE`).
