# Seerr Watch Auditor (`v1.5.0`)

Zero-dependency Python 3 CLI and daily systemd timer that audits Seerr media requests against Tautulli watch history and Radarr/Sonarr disk usage, posting Day-90 unwatched heads-up digests and Day-120 interactive Keep/Purge review cards strictly to Discord via [`seerr-discord-approver`](https://github.com/aol-/seerr-discord-approver) (with zero outbound user emails and no auto-deletion).

## Features

- **Full Request Ledger:** Exports `request_log.json`, `request_log.csv`, `warn_queue.json`, `stale_review_queue.json`, and `audit_meta.json`.
- **Storage-Reclaim Analytics (`--summary` / `--json` & `summary`):** Computes total tracked vs. reclaimable GB, breakdown by media type (`movie` / `tv`), aging buckets (`warn..purge`, `purge..2x`, `>=2x`), tag exemptions, kept/purged history, top requesters, and largest reclaim candidates across `scan`, `list`, and `summary`.
- **Grace-Period & Hard Tag Exemptions (`--exempt-tags` / `--grace-tags`):** Resolves Radarr/Sonarr `/api/v3/tag` labels automatically so tagged titles can either be fully excluded from warn/purge queues (`--exempt-tags keep-forever,exempt`) or receive extended grace windows (`--grace-tags seasonal=60,grace`).
- **HTTP Timeout & Exponential Retry Backoff:** Configurable `--http-timeout`, `--http-retries`, and `--http-backoff` retry transient `429`/`5xx` (honoring `Retry-After`) and network timeouts without retrying permanent `4xx` responses.
- **Discord-Only Localization (Zero Outbound Emails):** All Day-90 heads-up digests (`--warn-days 90`) and manual notices (`notify <media_id>`) are posted exclusively to the configured Discord channel via `seerr-discord-approver` (`POST /webhook/warn`) or an explicit `--discord-webhook`, never emailing Plex users and never falling back to Seerr's public Discord webhook.
- **Day-120 Discord Keep/Purge Cards (`--bot-url`):** Posts interactive **Keep** / **Purge** cards to Discord via `seerr-discord-approver` with persistent state tracking (`state.json`).
- **Permanent Watchlist-Safe Deletion (`delete <media_id> --confirm`):** Cancels active/queued Radarr/Sonarr & SABnzbd downloads before deletion (resolving unredacted SABnzbd API keys from local Radarr/Sonarr SQLite DBs, `sabnzbd.ini`, or `SABNZBD_URL`/`SABNZBD_API_KEY` instead of Sonarr v4 / Radarr v5 masked `"********"` API responses), deletes files with Arr import-list exclusion (`addImportExclusion=true` / `addImportListExclusion=true` + idempotent exclusion POST), clears the Seerr media record, and adds the TMDB ID to Seerr's `blocklist` (`POST /api/v1/blocklist`) so Plex Watchlist Sync cannot re-request deleted media (pass `--no-blocklist` to opt out).
- **Easy Re-Allow (`unblock <movie|tv> <tmdb_id>`):** Removes a previously purged item from both Seerr's blocklist and Radarr/Sonarr import-list exclusions.
- **Safe by Default:** Never auto-deletes media; requires explicit `delete <media_id> --confirm` or confirmed Discord Purge button click.
- **Zero Dependencies:** Uses only the Python 3 standard library.

## Usage

```bash
# Run scan with grace-period tag exemptions and JSON storage-reclaim summary
./seerr-watch-auditor --days 120 --warn-days 90 \
  --exempt-tags keep-forever,exempt \
  --grace-tags seasonal=60,holiday=120 \
  scan --bot-url http://127.0.0.1:8088 --max-daily-cards 5 --summary

# View storage-reclaim analytics (text or JSON)
./seerr-watch-auditor summary
./seerr-watch-auditor summary --json
./seerr-watch-auditor list --min-gb 20 --json

# Mark a media item as kept (excluded from future alerts)
./seerr-watch-auditor keep 1796

# Cancel queued downloads, delete via Radarr/Sonarr with exclusion, and blocklist in Seerr
./seerr-watch-auditor delete 1796 --confirm

# Re-allow a previously blocklisted title later
./seerr-watch-auditor unblock tv 81723
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

GPL-3.0-or-later (see `LICENSE`).
