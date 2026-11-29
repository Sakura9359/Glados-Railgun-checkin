import unittest
from unittest import mock

import checkin
from checkin import Accounts, CheckinResult, CheckinStatus, CookieEntry, Report

STATUS = {"code": 0, "data": {"leftDays": 300, "email": "someone@example.com", "name": "x"}}


def entry(index, name, code, email=""):
    e = CookieEntry.build(index, "gld:sess=x")
    e.name = name
    e.result = CheckinResult(domain="glados.cloud", code=code, points=20, days=300,
                             points_total=None, email=email)
    return e


class EmailExtractTest(unittest.TestCase):
    def test_left_days_unchanged(self):
        self.assertEqual(checkin.left_days(STATUS), 300)

    def test_status_email_is_extracted(self):
        self.assertEqual(checkin.status_email(STATUS), "someone@example.com")

    def test_status_email_missing_or_junk_is_empty(self):
        for payload in (None, {}, {"data": None}, {"data": {"email": None}},
                        {"data": {"email": "   "}}, {"data": {"email": 123}}):
            self.assertEqual(checkin.status_email(payload), "", payload)

    def test_status_email_is_stripped_and_truncated(self):
        self.assertEqual(checkin.status_email({"data": {"email": "  a@b.c  "}}), "a@b.c")
        long = "a" * 300 + "@example.com"
        self.assertLessEqual(len(checkin.status_email({"data": {"email": long}})), 120)


class ReportEmailTest(unittest.TestCase):
    def test_email_replaces_name_in_push_body(self):
        text = Report(Accounts([entry(1, "主号", CheckinStatus.REPEAT, "someone@example.com")])).render()
        self.assertIn("someone@example.com", text)
        self.assertNotIn("主号", text)

    def test_no_email_falls_back_to_name(self):
        # 探测失败时拿不到邮箱，不能因此丢失账号标识
        text = Report(Accounts([entry(1, "主号", CheckinStatus.FAILURE, "")])).render()
        self.assertIn("主号", text)

    def test_neither_email_nor_name_renders(self):
        text = Report(Accounts([entry(1, "", CheckinStatus.FAILURE, "")])).render()
        self.assertIn("#1", text)
        self.assertNotIn("未命名", text)


class CheckinFillsEmailTest(unittest.TestCase):
    def test_checkin_stores_email_from_probe(self):
        # 探测阶段已经拿到 status，邮箱应随之写进结果，不再多发请求
        cfg = checkin.Config.__new__(checkin.Config)
        cfg.verbose = False
        cfg.exchange_plan = "none"
        e = CookieEntry.build(1, "gld:sess=x", name="主号")

        api = mock.MagicMock()
        api.__enter__.return_value = api
        api.__exit__.return_value = False
        api.checkin.return_value = CheckinResult(code=CheckinStatus.REPEAT)
        api.get_points.return_value = None

        with mock.patch.object(checkin.CookieEntry, "_resolve_domain", return_value=("glados.cloud", 300, "someone@example.com")), \
                mock.patch.object(checkin, "API", return_value=api):
            e.checkin(cfg, checkin.RunBudget(60))

        self.assertEqual(e.result.email, "someone@example.com")


if __name__ == "__main__":
    unittest.main()
