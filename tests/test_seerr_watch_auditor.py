#!/usr/bin/env python3
"""Unit tests for Seerr Watch Auditor (mocked SQLite & HTTP, zero live calls)."""

from __future__ import annotations

import datetime as dt
import importlib.machinery
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "seerr-watch-auditor"
_LOADER = importlib.machinery.SourceFileLoader("seerr_watch_auditor_mod", str(SCRIPT_PATH))
_SPEC = importlib.util.spec_from_loader("seerr_watch_auditor_mod", _LOADER)
assert _SPEC is not None
auditor = importlib.util.module_from_spec(_SPEC)
_LOADER.exec_module(auditor)


def _create_mock_seerr_env(root: Path, now: dt.datetime) -> dict[str, Path]:
    seerr_dir = root / "seerr"
    (seerr_dir / "db").mkdir(parents=True, exist_ok=True)
    seerr_cfg = seerr_dir / "settings.json"
    seerr_cfg.write_text(json.dumps({"main": {"apiKey": "seerr-test-key"}}), encoding="utf-8")

    db_path = seerr_dir / "db" / "db.sqlite3"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE user (id INTEGER PRIMARY KEY, plexUsername TEXT, username TEXT, email TEXT);
        CREATE TABLE media (
            id INTEGER PRIMARY KEY,
            tmdbId INTEGER,
            tvdbId INTEGER,
            status INTEGER,
            ratingKey TEXT,
            ratingKey4k TEXT,
            externalServiceId INTEGER,
            mediaAddedAt TEXT,
            updatedAt TEXT
        );
        CREATE TABLE media_request (
            id INTEGER PRIMARY KEY,
            type TEXT,
            status INTEGER,
            isAutoRequest INTEGER,
            createdAt TEXT,
            mediaId INTEGER,
            requestedById INTEGER
        );
        """
    )

    def _ago(days: int) -> str:
        return (now - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    conn.execute("INSERT INTO user VALUES (1, 'alice', 'alice', 'alice@example.test')")
    conn.execute("INSERT INTO user VALUES (2, 'bob', 'bob', 'bob@example.test')")
    # media 10: 150d old movie (stale)
    conn.execute("INSERT INTO media VALUES (10, 1001, NULL, 5, 'rk10', NULL, 501, ?, ?)", (_ago(150), _ago(150)))
    conn.execute("INSERT INTO media_request VALUES (101, 'movie', 2, 0, ?, 10, 1)", (_ago(152),))
    # media 11: 150d old movie with exempt tag 'keep-forever'
    conn.execute("INSERT INTO media VALUES (11, 1002, NULL, 5, 'rk11', NULL, 502, ?, ?)", (_ago(150), _ago(150)))
    conn.execute("INSERT INTO media_request VALUES (102, 'movie', 2, 0, ?, 11, 1)", (_ago(152),))
    # media 12: 140d old TV show with grace tag 'seasonal' (+60d -> effective warn 150d, purge 180d)
    conn.execute("INSERT INTO media VALUES (12, 2001, 3001, 5, 'rk12', NULL, 601, ?, ?)", (_ago(140), _ago(140)))
    conn.execute("INSERT INTO media_request VALUES (103, 'tv', 2, 0, ?, 12, 2)", (_ago(142),))
    # media 13: 100d old movie (in Day-90 warn queue, below Day-120 purge)
    conn.execute("INSERT INTO media VALUES (13, 1003, NULL, 5, 'rk13', NULL, 503, ?, ?)", (_ago(100), _ago(100)))
    conn.execute("INSERT INTO media_request VALUES (104, 'movie', 2, 0, ?, 13, 2)", (_ago(101),))
    # media 14: 260d old TV show (>= 2x purge threshold, aging bucket over_2x_purge)
    conn.execute("INSERT INTO media VALUES (14, 2002, 3002, 5, 'rk14', NULL, 602, ?, ?)", (_ago(260), _ago(260)))
    conn.execute("INSERT INTO media_request VALUES (105, 'tv', 2, 0, ?, 14, 1)", (_ago(262),))
    conn.commit()
    conn.close()

    rad_cfg = root / "radarr_config.xml"
    rad_cfg.write_text("<Config><ApiKey>rad-key</ApiKey></Config>", encoding="utf-8")
    son_cfg = root / "sonarr_config.xml"
    son_cfg.write_text("<Config><ApiKey>son-key</ApiKey></Config>", encoding="utf-8")
    tau_cfg = root / "tautulli.ini"
    tau_cfg.write_text("[General]\napi_key = tau-key\n", encoding="utf-8")
    data_dir = root / "data"
    return {
        "seerr_cfg": seerr_cfg,
        "rad_cfg": rad_cfg,
        "son_cfg": son_cfg,
        "tau_cfg": tau_cfg,
        "data_dir": data_dir,
    }


class TestHttpRetryAndTagHelpers(unittest.TestCase):
    def test_http_json_retries_transient_503_and_429_with_retry_after(self) -> None:
        sleeps: list[float] = []
        calls = {"n": 0}

        class _FakeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return b'{"ok": true}'

        def _fake_urlopen(req, timeout=20):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {"Retry-After": "1.5"}, io.BytesIO(b""))
            if calls["n"] == 2:
                raise urllib.error.URLError("temporary dns glitch")
            return _FakeResp()

        with mock.patch.object(auditor.urllib.request, "urlopen", side_effect=_fake_urlopen):
            st, body = auditor._http_json(
                "http://127.0.0.1:5055/api/v1/status",
                timeout=5.0,
                retries=3,
                backoff=0.25,
                sleep_fn=sleeps.append,
            )
        self.assertEqual(st, 200)
        self.assertEqual(body, {"ok": True})
        self.assertEqual(calls["n"], 3)
        self.assertEqual(sleeps, [1.5, 0.5])

    def test_http_json_does_not_retry_permanent_404(self) -> None:
        sleeps: list[float] = []
        calls = {"n": 0}

        def _fake_urlopen(req, timeout=20):
            calls["n"] += 1
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b""))

        with mock.patch.object(auditor.urllib.request, "urlopen", side_effect=_fake_urlopen):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                auditor._http_json(
                    "http://127.0.0.1:5055/api/v1/missing",
                    timeout=5.0,
                    retries=3,
                    backoff=0.25,
                    sleep_fn=sleeps.append,
                )
            ctx.exception.close()
        self.assertEqual(ctx.exception.code, 404)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(sleeps, [])

    def test_invalid_env_var_helpers_fallback_cleanly(self) -> None:
        with mock.patch.dict(
            auditor.os.environ,
            {
                "SEERR_AUDITOR_HTTP_TIMEOUT": "abc",
                "SEERR_AUDITOR_HTTP_RETRIES": "nope",
                "SEERR_AUDITOR_HTTP_BACKOFF": "nan",
            },
            clear=False,
        ):
            self.assertEqual(auditor._env_float("SEERR_AUDITOR_HTTP_TIMEOUT", 20.0, min_val=1.0), 20.0)
            self.assertEqual(auditor._env_int("SEERR_AUDITOR_HTTP_RETRIES", 3, min_val=0), 3)
            self.assertEqual(auditor._env_float("SEERR_AUDITOR_HTTP_BACKOFF", 0.5, min_val=0.0), 0.5)

    def test_tag_exemption_and_grace_period_evaluation(self) -> None:
        exempt = auditor.parse_exempt_tags("Keep-Forever, exempt")
        grace = auditor.parse_grace_tags("seasonal=60, holiday", default_extra_days=90)
        self.assertEqual(exempt, {"keep-forever", "exempt"})
        self.assertEqual(grace, {"seasonal": 60, "holiday": 90})

        res_ex = auditor.evaluate_tag_exemption(["keep-forever", "seasonal"], exempt, grace, 90, 120)
        self.assertTrue(res_ex["exempt"])
        self.assertEqual(res_ex["exempt_reason"], "tag:keep-forever")

        res_gr = auditor.evaluate_tag_exemption(["seasonal", "holiday"], exempt, grace, 90, 120)
        self.assertFalse(res_gr["exempt"])
        self.assertEqual(res_gr["grace_extra_days"], 90)
        self.assertEqual(res_gr["effective_warn_days"], 180)
        self.assertEqual(res_gr["effective_purge_days"], 210)
        self.assertIn("grace-tag:holiday", res_gr["exempt_reason"])


class TestScanAnalyticsAndCLI(unittest.TestCase):
    def test_scan_with_tag_exemptions_grace_periods_and_json_summary(self) -> None:
        now = dt.datetime.now(dt.timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            paths = _create_mock_seerr_env(Path(td), now)

            def _fake_http(url: str, headers=None, method="GET", body=None, **_kwargs):
                if url.endswith("/api/v3/tag") and ":7878" in url:
                    return 200, [{"id": 1, "label": "keep-forever"}]
                if url.endswith("/api/v3/tag") and ":8989" in url:
                    return 200, [{"id": 2, "label": "seasonal"}]
                if url.endswith("/api/v3/movie"):
                    return 200, [
                        {"id": 501, "tmdbId": 1001, "title": "Stale Movie", "year": 2021, "sizeOnDisk": 20 * 1024**3, "tags": []},
                        {"id": 502, "tmdbId": 1002, "title": "Protected Classic", "year": 1999, "sizeOnDisk": 30 * 1024**3, "tags": [1]},
                        {"id": 503, "tmdbId": 1003, "title": "Warming Film", "year": 2023, "sizeOnDisk": 15 * 1024**3, "tags": []},
                    ]
                if url.endswith("/api/v3/series"):
                    return 200, [
                        {"id": 601, "tvdbId": 3001, "title": "Holiday Special", "year": 2022, "statistics": {"sizeOnDisk": 25 * 1024**3}, "tags": [2]},
                        {"id": 602, "tvdbId": 3002, "title": "Ancient Show", "year": 2019, "statistics": {"sizeOnDisk": 40 * 1024**3}, "tags": []},
                    ]
                if "cmd=get_history" in url:
                    return 200, {"response": {"data": {"data": []}}}
                return 200, {}

            argv = [
                "--seerr-config", str(paths["seerr_cfg"]),
                "--radarr-config", str(paths["rad_cfg"]),
                "--sonarr-config", str(paths["son_cfg"]),
                "--tautulli-config", str(paths["tau_cfg"]),
                "--data-dir", str(paths["data_dir"]),
                "--days", "120",
                "--warn-days", "90",
                "--exempt-tags", "keep-forever",
                "--grace-tags", "seasonal=60",
                "scan",
                "--json",
            ]
            buf = io.StringIO()
            with mock.patch.object(auditor, "_http_json", side_effect=_fake_http), redirect_stdout(buf):
                rc = auditor.main(argv)
            self.assertEqual(rc, 0)
            summary = json.loads(buf.getvalue())

            # Media 10 (20 GB) and Media 14 (40 GB) are stale; Media 11 is tag-exempt; Media 12 has +60d grace; Media 13 is in warn queue
            self.assertEqual(summary["stale_count"], 2)
            self.assertEqual(summary["reclaimable_gb"], 60.0)
            self.assertEqual(summary["warn_count"], 1)
            self.assertEqual(summary["warn_gb"], 15.0)
            self.assertEqual(summary["exempt_count"], 1)
            self.assertEqual(summary["exempt_gb"], 30.0)
            self.assertEqual(summary["grace_extended_count"], 1)
            self.assertEqual(summary["grace_extended_gb"], 25.0)
            self.assertEqual(summary["by_media_type"]["movie"]["size_gb"], 20.0)
            self.assertEqual(summary["by_media_type"]["tv"]["size_gb"], 40.0)
            self.assertEqual(summary["aging_buckets"]["purge_to_2x"]["count"], 1)
            self.assertEqual(summary["aging_buckets"]["over_2x_purge"]["count"], 1)

            # Verify list --json and summary --summary work from persisted data_dir
            buf_list = io.StringIO()
            with redirect_stdout(buf_list):
                rc_list = auditor.main(["--data-dir", str(paths["data_dir"]), "list", "--min-gb", "30", "--json"])
            self.assertEqual(rc_list, 0)
            list_payload = json.loads(buf_list.getvalue())
            self.assertEqual(len(list_payload["items"]), 1)
            self.assertEqual(list_payload["items"][0]["title"], "Ancient Show")

            buf_sum = io.StringIO()
            with redirect_stdout(buf_sum):
                rc_sum = auditor.main(["--data-dir", str(paths["data_dir"]), "summary"])
            self.assertEqual(rc_sum, 0)
            self.assertIn("STORAGE RECLAIM ANALYTICS", buf_sum.getvalue())
            self.assertIn("60.00 GB", buf_sum.getvalue())

            # Keep removes item from stale queue and updates state.json
            buf_keep = io.StringIO()
            with redirect_stdout(buf_keep):
                rc_keep = auditor.main(["--data-dir", str(paths["data_dir"]), "keep", "10"])
            self.assertEqual(rc_keep, 0)
            stale_after = json.loads((paths["data_dir"] / "stale_review_queue.json").read_text(encoding="utf-8"))
            self.assertEqual([x["media_id"] for x in stale_after], [14])

    def test_delete_requires_confirm_and_executes_clean_pipeline(self) -> None:
        now = dt.datetime.now(dt.timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            paths = _create_mock_seerr_env(Path(td), now)
            paths["data_dir"].mkdir(parents=True, exist_ok=True)
            (paths["data_dir"] / "request_log.json").write_text(
                json.dumps(
                    [
                        {
                            "request_id": 101,
                            "media_id": 10,
                            "media_type": "movie",
                            "tmdb_id": 1001,
                            "arr_id": 501,
                            "title": "Stale Movie",
                            "year": "2021",
                            "size_gb": 20.0,
                        }
                    ]
                ),
                encoding="utf-8",
            )
            calls: list[tuple[str, str]] = []

            def _fake_http(url: str, headers=None, method="GET", body=None, **_kwargs):
                calls.append((method, url))
                if "/api/v3/queue" in url and method == "GET":
                    return 200, {"records": [{"id": 9, "movieId": 501}]}
                if "/api/v3/downloadclient" in url:
                    return 200, []
                if "/api/v3/exclusions" in url and method == "GET":
                    return 200, []
                if "/api/v1/auth/me" in url:
                    return 200, {"id": 1}
                return 200, {}

            buf = io.StringIO()
            with mock.patch.object(auditor, "_http_json", side_effect=_fake_http), redirect_stdout(buf):
                rc = auditor.main(
                    [
                        "--seerr-config", str(paths["seerr_cfg"]),
                        "--radarr-config", str(paths["rad_cfg"]),
                        "--data-dir", str(paths["data_dir"]),
                        "delete", "10", "--confirm",
                    ]
                )
            self.assertEqual(rc, 0)
            # Verify queue cancelled -> movie deleted -> exclusion added -> Seerr media deleted -> Seerr blocklisted
            methods_urls = [f"{m} {u}" for m, u in calls]
            self.assertTrue(any("DELETE" in s and "/api/v3/queue/9" in s for s in methods_urls))
            self.assertTrue(any("DELETE" in s and "/api/v3/movie/501?deleteFiles=true&addImportExclusion=true" in s for s in methods_urls))
            self.assertTrue(any("DELETE" in s and "/api/v1/media/10" in s for s in methods_urls))
            self.assertTrue(any("POST" in s and "/api/v1/blocklist" in s for s in methods_urls))

    def test_config_file_errors_allowlist_and_json_stdout_purity_on_warn_post(self) -> None:
        now = dt.datetime.now(dt.timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Missing --config returns exit 2
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_missing = auditor.main(["--config", str(root / "does-not-exist.json"), "summary"])
            self.assertEqual(rc_missing, 2)
            self.assertIn("not found", err_buf.getvalue().lower())

            # Malformed --config returns exit 2
            bad_cfg = root / "bad.json"
            bad_cfg.write_text("{broken", encoding="utf-8")
            err_buf2 = io.StringIO()
            with redirect_stderr(err_buf2):
                rc_bad = auditor.main(["--config", str(bad_cfg), "summary"])
            self.assertEqual(rc_bad, 2)
            self.assertIn("failed parsing", err_buf2.getvalue().lower())

            # Config JSON cannot override 'command' and --json stdout remains pure even when posting warn digest
            paths = _create_mock_seerr_env(root, now)
            good_cfg = root / "cfg.json"
            good_cfg.write_text(json.dumps({"command": "delete", "days": 120, "warn_days": 90}), encoding="utf-8")

            def _fake_http(url: str, headers=None, method="GET", body=None, **_kwargs):
                if url.endswith("/api/v3/tag"):
                    return 200, []
                if url.endswith("/api/v3/movie"):
                    return 200, [
                        {"id": 503, "tmdbId": 1003, "title": "Warming Film", "year": 2023, "sizeOnDisk": 15 * 1024**3, "tags": []},
                    ]
                if url.endswith("/api/v3/series"):
                    return 200, []
                if "cmd=get_history" in url:
                    return 200, {"response": {"data": {"data": []}}}
                if url.endswith("/webhook/warn"):
                    return 200, {"ok": True, "posted": 1}
                return 200, {}

            out_buf = io.StringIO()
            err_buf3 = io.StringIO()
            with (
                mock.patch.object(auditor, "_http_json", side_effect=_fake_http),
                redirect_stdout(out_buf),
                redirect_stderr(err_buf3),
            ):
                rc = auditor.main(
                    [
                        "--config", str(good_cfg),
                        "--seerr-config", str(paths["seerr_cfg"]),
                        "--radarr-config", str(paths["rad_cfg"]),
                        "--sonarr-config", str(paths["son_cfg"]),
                        "--tautulli-config", str(paths["tau_cfg"]),
                        "--data-dir", str(paths["data_dir"]),
                        "scan",
                        "--bot-url", "http://127.0.0.1:8088",
                        "--send-warn-emails",
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            parsed = json.loads(out_buf.getvalue())
            self.assertEqual(parsed["version"], auditor.VERSION)
            self.assertIn("Outbound emails are disabled", err_buf3.getvalue())


if __name__ == "__main__":
    unittest.main()
