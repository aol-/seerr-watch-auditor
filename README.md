# Seerr Watch Auditor (`v1.3.1`)

Zero-dependency Python 3 CLI and daily systemd timer that audits Seerr media requests against Tautulli watch history and Radarr/Sonarr disk usage, warns requesters by email at Day 90 (30 days before removal review), and posts interactive Keep/Purge review cards to Discord at Day 120 via [`seerr-discord-approver`](https://github.com/aol-/seerr-discord-approver).

## Features

- **Full Request Ledger:** Exports `request_log.json`, `request_log.csv`, `warn_queue.json`, `stale_review_queue.json`, and `audit_meta.json`.
- **Day-90 Email Warnings (`--warn-days 90 --send-warn-emails`):** Groups unwatched Day 90–119 items by requester email (via `SMTP_*` env/flags or Seerr's built-in Email agent), supports `--skip-email-users` to exclude owner/admin accounts, and notifies users 30 days before Day-120 removal review.
- **Day-120 Discord Keep/Purge Cards (`--bot-url`):** Posts interactive **Keep** / **Purge** cards to Discord via `seerr-discord-approver` with persistent state tracking (`state.json`).
- **Permanent Watchlist-Safe Deletion (`delete <media_id> --confirm`):** Cancels active/queued Radarr/Sonarr & SABnzbd downloads before deletion (resolving unredacted SABnzbd API keys from local Radarr/Sonarr SQLite DBs, `sabnzbd.ini`, or `SABNZBD_URL`/`SABNZBD_API_KEY` instead of Sonarr v4 / Radarr v5 masked `"********"` API responses), deletes files with Arr import-list exclusion (`addImportExclusion=true` / `addImportListExclusion=true` + idempotent exclusion POST), clears the Seerr media record, and adds the TMDB ID to Seerr's `blocklist` (`POST /api/v1/blocklist`) so Plex Watchlist Sync cannot re-request deleted media (pass `--no-blocklist` to opt out).
- **Easy Re-Allow (`unblock <movie|tv> <tmdb_id>`):** Removes a previously purged item from both Seerr's blocklist and Radarr/Sonarr import-list exclusions.
- **Safe by Default:** Never auto-deletes media; requires explicit `delete <media_id> --confirm` or confirmed Discord Purge button click.
- **Zero Dependencies:** Uses only the Python 3 standard library.

## Usage

```bash
# Run scan with Day-90 user emails and Day-120 interactive Discord cards
./seerr-watch-auditor --days 120 --warn-days 90 --skip-email-users admin scan --send-warn-emails --bot-url http://127.0.0.1:8088 --max-daily-cards 5

# List stale items >= 20 GB
./seerr-watch-auditor list --min-gb 20

# Mark a media item as kept (excluded from future alerts)
./seerr-watch-auditor keep 1796

# Cancel queued downloads, delete via Radarr/Sonarr with exclusion, and blocklist in Seerr
./seerr-watch-auditor delete 1796 --confirm

# Re-allow a previously blocklisted title later
./seerr-watch-auditor unblock tv 81723
```

## License

GPL-3.0-or-later (see `LICENSE`).
