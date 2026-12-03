"""Offline smoke tests: no network, no external services.

Run: cd backend && python -m unittest discover -s tests -t .
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import unittest

os.environ.setdefault("LT_DATA_DIR", tempfile.mkdtemp(prefix="lt-test-"))
# the API tests below predate the login screen; auth itself is covered separately
os.environ.setdefault("LT_AUTH", "off")

from fastapi.testclient import TestClient  # noqa: E402

from app.data import airports_repo, type_scores  # noqa: E402
from app.main import app  # noqa: E402
from app.services import geo, predict  # noqa: E402


class AirportTests(unittest.TestCase):
    def test_resolve_by_iata(self):
        ap = airports_repo.resolve("PVG")
        self.assertEqual(ap["icao"], "ZSPD")

    def test_search_chinese_city(self):
        codes = [a["iata"] for a in airports_repo.search("上海")]
        self.assertIn("PVG", codes)

    def test_timezone_attached(self):
        ap = airports_repo.public(airports_repo.resolve("LHR"))
        self.assertEqual(ap["timezone"], "Europe/London")


class ScoringTests(unittest.TestCase):
    def test_rare_type_beats_narrowbody(self):
        self.assertGreater(type_scores.type_score("B748"), type_scores.type_score("A320"))

    def test_livery_hit_is_confirmed(self):
        rows = [{
            "flight_no": "CA1883", "mode": "dep", "time_utc": 1, "reg": "B-2006",
            "type": "B77W", "airline": "中国国际航空", "callsign": "", "hex": "",
            "other_iata": "PEK", "status": "", "source": "test",
        }]
        out = predict.build(rows)
        self.assertEqual(out[0]["tier"], "confirmed")
        self.assertGreaterEqual(out[0]["score"], 50)

    def test_unknown_reg_falls_back_to_watch(self):
        rows = [{
            "flight_no": "CK261", "mode": "arr", "time_utc": 1, "reg": "",
            "type": "B748", "airline": "中国货运航空", "callsign": "", "hex": "",
            "other_iata": "ANC", "status": "", "source": "test",
        }]
        out = predict.build(rows)
        self.assertIn(out[0]["tier"], ("watch", "likely"))


class GeometryTests(unittest.TestCase):
    def test_haversine_pvg_pek(self):
        km = geo.haversine_km((121.805, 31.1434), (116.5967, 40.0773))
        self.assertTrue(1050 < km < 1200, km)

    def test_downsample_keeps_endpoints(self):
        pts = [(i, 121.0, 31.0, 1000.0) for i in range(5000)]
        out = geo.downsample(pts, 400)
        self.assertLessEqual(len(out), 401)
        self.assertEqual(out[0], pts[0])
        self.assertEqual(out[-1], pts[-1])

    def test_linear_ramp_fills_missing_altitude(self):
        pts = [(1, 121.0, 31.0, None), (2, 121.1, 31.1, 9000.0), (3, 121.2, 31.2, None)]
        out = geo.linear_ramp(pts)
        self.assertTrue(all(p[3] is not None for p in out))


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_health(self):
        body = self.client.get("/api/health").json()
        self.assertTrue(body["ok"])
        self.assertGreater(body["liveries"], 10)

    def test_airport_search_endpoint(self):
        body = self.client.get("/api/airports/search", params={"q": "pvg"}).json()
        self.assertEqual(body["results"][0]["iata"], "PVG")

    def test_livery_crud(self):
        payload = {"reg": "B-TST", "airline": "T", "aircraft": "A320", "livery": "测试"}
        self.assertTrue(self.client.post("/api/liveries", json=payload).json()["ok"])
        listed = self.client.get("/api/liveries", params={"q": "TST"}).json()
        self.assertEqual(listed["count"], 1)
        self.assertTrue(self.client.delete("/api/liveries/B-TST").json()["ok"])

    def test_settings_roundtrip(self):
        res = self.client.put("/api/settings", json={"general": {"board_ttl": 321}}).json()
        self.assertEqual(res["config"]["general"]["board_ttl"], 321)
        self.client.put("/api/settings", json={"general": {"board_ttl": 900}})

    def test_unknown_airport_is_404(self):
        self.assertEqual(self.client.get("/api/board", params={"airport": "ZZZZ"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()


class AuthTests(unittest.TestCase):
    def test_password_hash_roundtrip(self):
        from app import auth

        stored = auth.hash_password("s3cret-pass")
        self.assertTrue(auth.verify_password("s3cret-pass", stored))
        self.assertFalse(auth.verify_password("wrong", stored))
        self.assertNotIn("s3cret-pass", stored)

    def test_token_invalidated_by_password_change(self):
        from app import auth, db

        db.user_set("t-user", auth.hash_password("first"))
        token = auth.issue_token("t-user")
        self.assertIsNotNone(auth.verify_token(token))
        db.user_set("t-user", auth.hash_password("second"))
        self.assertIsNone(auth.verify_token(token))
        db.conn().execute("DELETE FROM users WHERE username='t-user'")

    def test_api_requires_login_when_enabled(self):
        import os

        os.environ["LT_AUTH"] = "on"
        try:
            client = TestClient(app)
            self.assertEqual(client.get("/api/painted").status_code, 401)
            login = client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
            self.assertEqual(login.status_code, 200)
            self.assertEqual(client.get("/api/painted").status_code, 200)
            self.assertIn("user", client.get("/api/auth/me").json())
        finally:
            os.environ["LT_AUTH"] = "off"


class RoleTests(unittest.TestCase):
    """Multi-user: admin manages accounts, viewer is read-only."""

    def setUp(self):
        import os

        os.environ["LT_AUTH"] = "on"
        from app import auth as auth_mod

        auth_mod.ensure_default_user()
        self.admin = TestClient(app)
        res = self.admin.post("/api/auth/login",
                              json={"username": "admin", "password": "admin"})
        self.assertEqual(res.status_code, 200, res.text)

    def tearDown(self):
        import os

        from app import db

        db.user_delete("t-viewer")
        db.user_delete("t-admin2")
        os.environ["LT_AUTH"] = "off"

    def test_admin_can_create_viewer_and_viewer_cannot_write(self):
        created = self.admin.post("/api/auth/users",
                                  json={"username": "t-viewer", "password": "pass1234",
                                        "role": "viewer"})
        self.assertEqual(created.status_code, 200, created.text)

        viewer = TestClient(app)
        login = viewer.post("/api/auth/login",
                            json={"username": "t-viewer", "password": "pass1234"})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["user"]["role"], "viewer")
        # read is fine, write is not
        self.assertEqual(viewer.get("/api/painted").status_code, 200)
        blocked = viewer.post("/api/liveries",
                              json={"reg": "B-RO1", "livery": "should fail"})
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("只读", blocked.json()["detail"])
        # managing accounts is admin-only
        self.assertEqual(viewer.get("/api/auth/users").status_code, 403)

    def test_cannot_remove_last_admin_or_self(self):
        self.assertEqual(self.admin.delete("/api/auth/users/admin").status_code, 400)
        promoted = self.admin.post("/api/auth/users",
                                   json={"username": "t-admin2", "password": "pass1234",
                                         "role": "admin"})
        self.assertEqual(promoted.status_code, 200, promoted.text)
        # demoting yourself is refused
        self.assertEqual(
            self.admin.patch("/api/auth/users/admin", json={"role": "viewer"}).status_code,
            400,
        )
        self.assertEqual(
            self.admin.delete("/api/auth/users/admin").status_code, 400)

    def test_password_change_keeps_admin_role(self):
        """Regression: rotating a password used to demote the account."""
        from app import db

        res = self.admin.post("/api/auth/credentials", json={
            "current_password": "admin", "username": "admin", "new_password": "admin2",
        })
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["user"]["role"], "admin")
        self.assertEqual(db.user_role("admin"), "admin")
        # put it back for other tests
        db.user_set("admin", __import__("app.auth", fromlist=["hash_password"]).hash_password("admin"),
                    role="admin")

    def test_zero_admin_is_self_healed(self):
        from app import auth as auth_mod
        from app import db

        db.user_set("t-viewer", auth_mod.hash_password("pass1234"), role="viewer")
        for row in db.user_list():
            if row["username"] == "admin":
                db.user_update("admin", role="viewer")
        self.assertEqual(db.user_admins(), 0)
        self.assertTrue(auth_mod.ensure_default_user())
        self.assertGreaterEqual(db.user_admins(), 1)
        db.user_update("admin", role="admin")
        db.user_delete("t-viewer")

    def test_viewer_cannot_read_logs(self):
        self.admin.post("/api/auth/users",
                        json={"username": "t-viewer", "password": "pass1234", "role": "viewer"})
        viewer = TestClient(app)
        viewer.post("/api/auth/login", json={"username": "t-viewer", "password": "pass1234"})
        self.assertEqual(viewer.get("/api/logs").status_code, 403)
        # secrets never reach a read-only account
        body = viewer.get("/api/settings").json()
        for provider in body["config"]["providers"].values():
            for field in ("api_key", "client_secret", "secret_key"):
                self.assertNotEqual(provider.get(field), "real-key")

    def test_duplicate_username_is_rejected(self):
        first = self.admin.post("/api/auth/users",
                                json={"username": "t-viewer", "password": "pass1234"})
        self.assertEqual(first.status_code, 200)
        again = self.admin.post("/api/auth/users",
                                json={"username": "t-viewer", "password": "pass1234"})
        self.assertEqual(again.status_code, 400)


class PaintedTests(unittest.TestCase):
    def test_catalogue_has_images_and_no_invented_fields(self):
        from app.services import painted

        data = painted.load()
        self.assertGreater(data["count"], 300)
        self.assertGreater(data["coverage"]["with_image"], 300)
        sample = data["items"][0]
        self.assertTrue(sample["reg"])
        self.assertEqual(sample["age"], "")
        self.assertEqual(sample["flights"], [])
        self.assertIn("机龄", sample["missing"])

    def test_snapshot_enrichment_is_opt_in(self):
        import json

        from app import config
        from app.services import painted

        path = config.DATA_DIR / "painted_aircraft.json"
        path.write_text(json.dumps({
            "fetched_at": "2026-12-02T20:00:00+08:00",
            "items": [{"reg": "B6071", "age": "9.1 年", "aircraft_type": "A320",
                       "flights": [{"flight_no": "MU5101", "route": "SHA→PEK",
                                    "scheduled": "08:00", "actual": "", "status": "计划"}],
                       "snapshot_at": "2026-12-02"}],
        }, ensure_ascii=False), encoding="utf-8")
        try:
            data = painted.load(force=True)
            item = next(i for i in data["items"] if i["reg"] == "B6071")
            self.assertEqual(item["age"], "9.1 年")
            self.assertEqual(len(item["flights"]), 1)
            self.assertEqual(data["snapshot"]["present"], True)
        finally:
            path.unlink(missing_ok=True)
            painted.load(force=True)


class VfMcpTests(unittest.TestCase):
    """Parser only — the live MCP endpoint needs a paid API key."""

    def test_parse_flight_list(self):
        import datetime as dt

        from app.providers.schedule_vf_mcp import VfMcpSchedule

        provider = VfMcpSchedule({"enabled": True, "timeout": 5, "api_key": "x"})
        payload = ('{"data":[{"fnum":"MU2157","airline":"东方航空","dep":"SHA",'
                   '"arr":"PVG","sta":"11:05","std":"08:35","craftType":"A320",'
                   '"status":"计划"}]}')
        rows = provider._parse(payload, None, "arr", "PVG")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.flight_no, "MU2157")
        self.assertEqual(row.mode, "arr")
        self.assertEqual(row.other_iata, "SHA")
        self.assertEqual(row.type, "A320")
        self.assertIsNotNone(row.time_utc)
        self.assertGreater(row.time_utc, int(dt.datetime(2026, 1, 1).timestamp()))

    def test_parse_accepts_structured_and_wrapped_text(self):
        from app.providers.schedule_vf_mcp import VfMcpSchedule

        provider = VfMcpSchedule({"enabled": True, "timeout": 5, "api_key": "x"})
        structured = {"flights": [{"flightNo": "CA1883", "dep": "PEK", "arr": "PVG",
                                   "planArrTime": "2026-12-02 10:20"}]}
        rows = provider._parse("", structured, "arr", "PVG")
        self.assertEqual(rows[0].flight_no, "CA1883")
        wrapped = "查询结果如下：\n```json\n" + \
                  '{"list":[{"fnum":"HU7605","dep":"PEK","arr":"PVG"}]}' + "\n```"
        rows2 = provider._parse(wrapped, None, "arr", "PVG")
        self.assertEqual(rows2[0].flight_no, "HU7605")

    def test_mcp_requires_key(self):
        from app.providers.schedule_vf_mcp import VfMcpSchedule

        provider = VfMcpSchedule({"enabled": True, "timeout": 5, "api_key": ""})
        self.assertFalse(provider.configured())


class JsonExtractionTests(unittest.TestCase):
    """Relay preambles echo the request URL, which contains brackets."""

    def test_preamble_with_plugin_brackets(self):
        from app import net

        body = ("Title: Flightradar24 API\n"
                "URL Source: https://r.jina.ai/https://api.flightradar24.com/"
                "common/v1/airport.json?code=NKG&plugin[]=schedule&page=1\n\n"
                "Markdown Content://n"
                '{"result":{"response":{"airport":{"pluginData":{"schedule":'
                '{"arrivals":{"data":[]}}}}}}}')
        parsed = net.extract_json(body)
        self.assertIsInstance(parsed, dict)
        self.assertIn("result", parsed)

    def test_fenced_json_and_garbage(self):
        from app import net

        self.assertEqual(net.extract_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertIs(net.extract_json("no json here"), net._FAILED)


class Fr24PayloadTests(unittest.TestCase):
    """FR24 (and the relay) shuffle the wrapper levels; the parser must cope."""

    def setUp(self):
        from app.providers.schedule_fr24 import Fr24Schedule

        self.provider = Fr24Schedule({"enabled": True, "timeout": 5,
                                      "base_url": "https://example/x", "pages": 1})

    def test_official_shape(self):
        payload = {"result": {"response": {"airport": {"pluginData": {"schedule": {
            "page": {"total": 1},
            "arrivals": {"data": [{"flight": {
                "identification": {"number": {"default": "MU5101"}},
                "time": {"scheduled": {"arrival": 1764700000}},
                "aircraft": {"registration": "B-5976", "model": {"code": "A333"}},
                "airline": {"name": "中国东方航空"},
                "airport": {"origin": {"code": {"iata": "PEK"}}},
            }}]},
            "departures": {"data": [{"flight": {
                "identification": {"number": {"default": "CA1883"}},
                "airport": {"destination": {"code": {"iata": "PEK"}}},
            }}]},
        }}}}}}
        rows, _ = self.provider._parse(payload)
        self.assertEqual({(r.flight_no, r.mode) for r in rows},
                         {("MU5101", "arr"), ("CA1883", "dep")})
        arr = next(r for r in rows if r.mode == "arr")
        self.assertEqual(arr.reg, "B-5976")
        self.assertEqual(arr.other_iata, "PEK")

    def test_relay_wraps_in_list_or_string(self):
        body = '{"arrivals": {"data": [{"flight": {"identification": {"callsign": "CSN3001"}}}]}}'
        in_list = [{"schedule": {"arrivals": {"data": [
            {"flight": {"identification": {"number": {"default": "CZ3001"}}}},
        ]}}}]
        for payload in (in_list, body, {"content": body}):
            rows, _ = self.provider._parse(payload)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].mode, "arr")

    def test_ignores_plugin_setting_schedule(self):
        """`result.request.plugin-setting.schedule` is just mode/timestamp."""
        payload = {
            "result": {
                "request": {"plugin-setting": {"schedule": {"mode": "", "timestamp": 1}}},
                "response": {"airport": {"pluginData": {"schedule": {
                    "arrivals": {"page": {"total": 4}, "data": [{"flight": {
                        "identification": {"number": {"default": "9H8469"}},
                        "time": {"scheduled": {"arrival": 1796299200}},
                    }}]},
                }}}},
            },
            "_api": {"copyright": "x"},
        }
        rows, total = self.provider._parse(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].flight_no, "9H8469")
        self.assertEqual(rows[0].time_utc, 1796299200)
        self.assertEqual(total, 4)

    def test_unexpected_shape_reports_what_came_back(self):
        from app.errors import ProviderError

        with self.assertRaises(ProviderError) as ctx:
            self.provider._parse({"code": 500, "msg": "blocked"})
        self.assertIn("返回结构", str(ctx.exception))
        self.assertIn("code", str(ctx.exception))


class ScheduleCooldownTests(unittest.TestCase):
    def test_cooldown_key_is_per_airport(self):
        import datetime as dt

        from app.services import schedule

        day = dt.date(2026, 12, 2)
        self.assertNotEqual(schedule._key("schedule_fr24", "NKG", day),
                            schedule._key("schedule_fr24", "PVG", day))
        # local sources may be excluded from cooldown; the set must exist
        self.assertIsInstance(schedule._NO_COOLDOWN, set)


class RunwayMathTests(unittest.TestCase):
    def test_bearing_and_destination(self):
        from app.services import runways

        self.assertAlmostEqual(runways._bearing((0, 0), (1, 0)), 0, places=1)
        self.assertAlmostEqual(runways._bearing((0, 0), (0, 1)), 90, places=1)
        lat, lon = runways._destination(31.0, 121.0, 90, 10000)
        self.assertGreater(lon, 121.0)
        self.assertAlmostEqual(lat, 31.0, places=2)

    def test_advice_picks_runway_into_wind(self):
        from app.services import runways

        rwy = {
            "ref": "17L/35R", "length_m": 4000,
            "ends": [
                {"name": "17L", "heading": 170.0, "threshold": [31.16, 121.8]},
                {"name": "35R", "heading": 350.0, "threshold": [31.12, 121.79]},
            ],
        }
        wind = {"dir": 175, "speed_kmh": 36, "speed_kt": 19.4, "gust_kmh": 0}
        ends, active, notes = runways.advice([rwy], wind)
        self.assertEqual(active, "17L")
        self.assertTrue(any("17L" in n for n in notes))
        self.assertGreater(ends[0]["headwind_kmh"], 0)

    def test_solar_position_is_sane(self):
        import datetime as dt

        from app.services import runways

        noon = dt.datetime(2026, 6, 21, 4, 0, tzinfo=dt.timezone.utc).timestamp()  # 12:00 CST
        sun = runways.solar_position(31.14, 121.8, noon, "Asia/Shanghai")
        self.assertGreater(sun["elevation"], 60)
        self.assertLess(sun["elevation"], 90)
        self.assertTrue(sun["sunrise"] < sun["sunset"])


class AdsbEndpointTests(unittest.TestCase):
    def test_unconfigured_provider_is_reported_not_faked(self):
        """No adsb source enabled => say so, never invent aircraft."""
        client = TestClient(app)
        client.put("/api/settings", json={"providers": {"adsb_lol": {"enabled": False}}})
        try:
            body = client.get("/api/adsb/nearby", params={"airport": "PVG"}).json()
            self.assertFalse(body["configured"])
            self.assertEqual(body["aircraft"], [])
            self.assertIn("数据源", body["note"])
        finally:
            client.put("/api/settings", json={"providers": {"adsb_lol": {"enabled": True}}})

    def test_keyless_source_is_available(self):
        from app.providers.registry import get

        provider = get("adsb_lol")
        self.assertTrue(provider.configured())


POOL_HTML = """
<html><body><script>
const POOL = [
  {"r": "B6071", "u": "https://file.example/a.png", "n": "中国国际航空-锦礼号"},
  {"r": "B8603", "u": "", "n": "四川航空-五粮液彩绘机"},
  {"r": "B8438", "u": "https://file.example/c.png", "n": "五粮液"},
  {"r": "B8700", "u": "https://file.example/d.png", "n": "B8700 -鼎植口腔彩绘机"},
  {"r": "B6071", "u": "https://file.example/dup.png", "n": "重复条目"}
];
</script></body></html>
"""


class PaintedCrawlTests(unittest.TestCase):
    """The crawler parses the package HTML; no network is touched here."""

    def test_parse_pool_and_normalise(self):
        from app.services import painted_crawl

        pool = painted_crawl.parse_pool(POOL_HTML)
        self.assertEqual(len(pool), 5)
        items = painted_crawl.normalise_rows(pool, "https://src")
        self.assertEqual(len(items), 4)          # duplicate registration dropped
        first = items[0]
        self.assertEqual(first["reg"], "B-6071")
        self.assertEqual(first["airline"], "中国国际航空")
        self.assertEqual(first["paint_name"], "锦礼号")
        self.assertTrue(first["image_url"])

    def test_unknown_prefix_is_not_an_airline(self):
        from app.services import painted_crawl

        self.assertEqual(painted_crawl.split_name("五粮液"), ("", "五粮液"))
        self.assertEqual(
            painted_crawl.split_name("B8700 -鼎植口腔彩绘机"), ("", "鼎植口腔彩绘机")
        )
        self.assertEqual(
            painted_crawl.split_name("海南航空-蜜雪冰城彩绘机"),
            ("海南航空", "蜜雪冰城彩绘机"),
        )

    def test_bad_html_raises_instead_of_empty_catalogue(self):
        from app.services import painted_crawl

        with self.assertRaises(ValueError):
            painted_crawl.parse_pool("<html>no data here</html>")

    def test_cache_layer_wins_over_seed(self):
        import json

        from app import config
        from app.services import painted, painted_crawl

        path = config.DATA_DIR / "painted_crawl.json"
        path.write_text(json.dumps({
            "fetched_at": "2026-12-02T12:00:00+0800",
            "source": "test",
            "items": [{"reg": "B-6071", "name": "官网新名", "paint_name": "官网新名",
                       "airline": "中国国际航空", "image_url": "https://x/y.png"}],
        }, ensure_ascii=False), encoding="utf-8")
        try:
            data = painted.load(force=True)
            item = next(i for i in data["items"] if i["reg"].replace("-", "") == "B6071")
            self.assertEqual(item["name"], "官网新名")
            self.assertTrue(data["cache"]["present"])
            self.assertEqual(data["cache"]["items"], 1)
        finally:
            path.unlink(missing_ok=True)
            painted.load(force=True)
        self.assertFalse(painted_crawl.cache_info()["present"])


class LiveryJsonTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_export_is_a_downloadable_envelope(self):
        res = self.client.get("/api/liveries/export")
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment", res.headers["content-disposition"])
        body = res.json()
        self.assertEqual(body["kind"], "livery-registry")
        self.assertGreater(body["count"], 10)
        self.assertIn("reg", body["items"][0])

    def test_import_merge_then_cleanup(self):
        items = [
            {"reg": "b-imp1", "livery": "导入测试一", "airline": "测试航司", "verified": 1},
            {"reg": "B-IMP2", "livery": "导入测试二"},
            {"reg": "", "livery": "坏数据"},
            {"livery": "没有注册号"},
        ]
        preview = self.client.post(
            "/api/liveries/import", json={"items": items, "mode": "merge", "dry_run": True}
        ).json()
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["imported"], 2)
        self.assertEqual(preview["skipped"], 2)

        done = self.client.post(
            "/api/liveries/import", json={"items": items, "mode": "merge"}
        ).json()
        self.assertEqual(done["added"], 2)
        listed = self.client.get("/api/liveries", params={"q": "导入测试"}).json()
        self.assertEqual(listed["count"], 2)

        again = self.client.post(
            "/api/liveries/import", json={"items": items, "mode": "merge"}
        ).json()
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["updated"], 2)

        for reg in ("B-IMP1", "B-IMP2"):
            self.client.delete(f"/api/liveries/{reg}")

    def test_import_rejects_body_without_items(self):
        res = self.client.post("/api/liveries/import", json={"mode": "merge"})
        self.assertEqual(res.status_code, 400)

    def test_import_accepts_export_file_shape(self):
        exported = self.client.get("/api/liveries/export").json()
        preview = self.client.post(
            "/api/liveries/import",
            json={"items": exported["items"], "mode": "merge", "dry_run": True},
        ).json()
        self.assertEqual(preview["added"], 0)
        self.assertEqual(preview["updated"], preview["imported"])
