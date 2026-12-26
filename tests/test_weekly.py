import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from blogbot.sources import sec_weekly as w  # noqa: E402

KST = dt.timezone(dt.timedelta(hours=9))


def sub(rows):
    return {"name": "TEST CORP", "filings": {"recent": {
        "form": [r[0] for r in rows], "filingDate": [r[1] for r in rows],
        "acceptanceDateTime": [r[2] for r in rows], "accessionNumber": [f"0000-26-{i:06d}" for i in range(len(rows))],
        "items": [r[3] for r in rows]}}}


class T(unittest.TestCase):
    def test_target_week_from_friday(self):
        wk = w.target_week(dt.datetime(2027, 1, 22, 9, 0, tzinfo=KST))  # 금요일
        self.assertEqual(wk[0], dt.date(2027, 1, 25))
        self.assertEqual(wk[-1], dt.date(2027, 1, 29))

    def test_predict_same_weekday(self):
        s = sub([("8-K", "2026-01-28", "2026-01-28T16:05:10.000Z", "2.02,9.01"),
                 ("10-Q", "2025-10-30", "", ""),
                 ("8-K", "2025-10-29", "2025-10-29T16:04:00.000Z", "2.02,9.01")])
        f = w.earnings_filings(s)
        self.assertEqual(len(f), 2)
        week = w.target_week(dt.datetime(2027, 1, 22, 9, 0, tzinfo=KST))
        last, us = w.predict(f, week)
        self.assertEqual(us, dt.date(2027, 1, 27))  # 2026-01-28 + 364일
        et = w.parse_accepted_et("20260128160510")
        self.assertEqual(w.ACC_RE.search("<ACCEPTANCE-DATETIME>20260128160510\n").group(1), "20260128160510")
        self.assertEqual(w.session_of(et), "post")
        self.assertEqual(et.astimezone(KST).strftime("%m-%d %H:%M"), "01-29 06:05")
        kd, desc = w.kst_slot(us, "post")
        self.assertEqual(kd, dt.date(2027, 1, 28))

    def test_skip_if_already_reported(self):
        s = sub([("8-K", "2027-01-15", "2027-01-15T07:00:00.000Z", "2.02"),
                 ("8-K", "2026-01-28", "2026-01-28T07:00:00.000Z", "2.02")])
        week = w.target_week(dt.datetime(2027, 1, 22, 9, 0, tzinfo=KST))
        self.assertIsNone(w.predict(w.earnings_filings(s), week))

    def test_dst_summer_pre_market(self):
        et = w.parse_accepted_et("2026-07-21T07:30:00.000Z")
        self.assertEqual(w.session_of(et), "pre")
        self.assertEqual(et.astimezone(KST).strftime("%H:%M"), "20:30")

    def test_past_quarters_derives_q4(self):
        def e(s, en, v, filed="2026-02-01"):
            return {"start": s, "end": en, "val": v, "filed": filed}
        facts = {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [
                e("2025-01-01", "2025-03-31", 100), e("2025-04-01", "2025-06-30", 110),
                e("2025-07-01", "2025-09-30", 120), e("2025-01-01", "2025-12-31", 460)]}},
            "EarningsPerShareDiluted": {"units": {"USD/shares": [e("2025-07-01", "2025-09-30", 1.5)]}}}}}
        rows = w.past_quarters(facts)
        self.assertEqual(rows[0]["end"], dt.date(2025, 12, 31))
        self.assertEqual(rows[0]["revenue"], 130)
        self.assertTrue(rows[0]["revenue_derived"])
        self.assertIsNone(rows[0]["eps"])
        self.assertEqual(rows[1]["eps"], 1.5)

    def test_build_post_html(self):
        week = w.target_week(dt.datetime(2027, 1, 22, 9, 0, tzinfo=KST))
        it = {"ticker": "TST", "company": "TEST <CORP>", "cik": 1, "us_date": dt.date(2027, 1, 27), "session": "post",
              "last_date": dt.date(2026, 1, 28), "last_kst": dt.datetime(2026, 1, 29, 6, 5, tzinfo=KST),
              "last_url": "https://www.sec.gov/x", "rows": [{"end": dt.date(2025, 12, 31), "revenue": 6.56e10,
                                                             "revenue_derived": False, "eps": 3.72}]}
        title, html = w.build_post(week, [it], {})
        self.assertIn("1월 25일~1월 29일", title)
        self.assertIn("656.0억 달러", html)
        self.assertIn("1월 28일(목) 아침", html)
        self.assertNotIn("<CORP>", html)


if __name__ == "__main__":
    unittest.main()
