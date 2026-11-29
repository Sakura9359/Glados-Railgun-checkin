import unittest
from unittest import mock

import checkin


class CliArgTest(unittest.TestCase):
    def test_main_returns_int_without_exiting(self):
        # 不传 Cookie → 配置错误，应返回 1 而不是抛 SystemExit
        with mock.patch.object(checkin, "Config", return_value=self._empty_config()):
            self.assertEqual(checkin.main([]), 1)

    def test_unknown_arg_is_rejected(self):
        with self.assertRaises(SystemExit):
            checkin.main(["--nope"])

    def test_help_exits_zero(self):
        with self.assertRaises(SystemExit) as ctx:
            checkin.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)

    def _empty_config(self):
        config = checkin.Config.__new__(checkin.Config)
        config.accounts = checkin.Accounts()
        config.load_error = "环境变量 GLADOS_COOKIES 未设置"
        return config


class IfNotCheckedTest(unittest.TestCase):
    def setUp(self):
        self.calls = []

    def _config(self):
        config = checkin.Config.__new__(checkin.Config)
        config.accounts = checkin.Accounts([checkin.CookieEntry.build(1, "gld:sess=abc")])
        config.load_error = ""
        config.push_key = ""
        config.serverchan_key = ""
        config.pushplus_token = ""
        return config

    def test_skips_and_does_not_push_when_everyone_checked_in(self):
        sent = []

        def fake_checkin(entry, config, budget=None):
            self.calls.append(entry.label)
            entry.result = checkin.CheckinResult(domain="glados.cloud", code=checkin.CheckinStatus.REPEAT)
            return entry.result

        with mock.patch.object(checkin, "Config", return_value=self._config()), \
                mock.patch.object(checkin.CookieEntry, "checkin", fake_checkin), \
                mock.patch.object(checkin.PushService, "send", lambda svc, report: sent.append(report)):
            code = checkin.main(["--if-not-checked"])

        self.assertEqual(code, 0)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(sent, [], "当天已签到不应再推送")

    def test_runs_normally_when_not_checked_in(self):
        sent = []

        def fake_checkin(entry, config, budget=None):
            entry.result = checkin.CheckinResult(
                domain="glados.cloud", points=20, code=checkin.CheckinStatus.SUCCESS
            )
            return entry.result

        with mock.patch.object(checkin, "Config", return_value=self._config()), \
                mock.patch.object(checkin.CookieEntry, "checkin", fake_checkin), \
                mock.patch.object(checkin.PushService, "send", lambda svc, report: sent.append(report)):
            code = checkin.main(["--if-not-checked"])

        self.assertEqual(code, 0)
        self.assertEqual(len(sent), 1)
        self.assertIn("成功 1", sent[0].title)

    def test_without_flag_always_pushes(self):
        sent = []

        def fake_checkin(entry, config, budget=None):
            entry.result = checkin.CheckinResult(domain="glados.cloud", code=checkin.CheckinStatus.REPEAT)
            return entry.result

        with mock.patch.object(checkin, "Config", return_value=self._config()), \
                mock.patch.object(checkin.CookieEntry, "checkin", fake_checkin), \
                mock.patch.object(checkin.PushService, "send", lambda svc, report: sent.append(report)):
            code = checkin.main([])

        self.assertEqual(code, 0)
        self.assertEqual(len(sent), 1, "不带 --if-not-checked 时应照常推送")


if __name__ == "__main__":
    unittest.main()
