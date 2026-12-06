# Seerr Watch Auditor (`seerr-watch-auditor`)

Zero-dependency Python CLI + systemd timer that audits every **Seerr** (Overseerr/Jellyseerr) media request against **Tautulli** watch history and **Radarr / Sonarr** disk usage.

## Features

- **Full Request Ledger (`scan`)**: Logs all Seerr requests (`request_log.json` and `request_log.csv`) with requester username/email, media type, title, availability age, disk size (`GB`), total plays, requester plays, and last watched date.
- **45-Day Unwatched Queue (`list`)**: Flags available requested media with **0 plays in the last `--days` days** (default `45`) in `stale_review_queue.json`, sorted by disk size descending — **never auto-deletes**.
- **Owner Digest & User Notice (`--notify-owner` / `notify <media_id>`)**: Sends a Discord embed to the owner webhook when stale items are found, and generates/logs a user notification record (`user_notified_at`) before removal.
- **Explicit Safe Deletion (`delete <media_id> --confirm`)**: Deletes files via Radarr/Sonarr (`deleteFiles=true`) and clears the Seerr media record only when `--confirm` is passed.

## Quick Start

```bash
install -Dm755 seerr-watch-auditor ~/.local/bin/seerr-watch-auditor
seerr-watch-auditor scan --days 45
seerr-watch-auditor list --min-gb 5
seerr-watch-auditor notify 123
seerr-watch-auditor delete 123 --confirm
```

## License

GPL-3.0-or-later — [labs.yuup.com](https://yuup.com/labs)
