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
        config.config_error = ""
        config.load_warnings = []
        return config

    def _config(self):
        config = self._empty_config()
        config.accounts = checkin.Accounts([checkin.CookieEntry.build(1, "gld:sess=abc")])
        config.load_error = ""
        config.push_key = ""
        config.serverchan_key = ""
        config.pushplus_token = ""
        return config

    def test_broken_config_file_exits_1_even_if_accounts_loaded(self):
        # 回归：config.json 读不了时必须拦住，不能当成「正常签到 0 个账号」然后退出 0
        config = self._config()
        config.config_error = "读取 config.json 失败：Expecting value"

        with mock.patch.object(checkin, "Config", return_value=config), \
                mock.patch.object(checkin.CookieEntry, "checkin",
                                  side_effect=AssertionError("配置错误时不该发起签到")), \
                mock.patch.object(checkin.PushService, "send", lambda svc, report: None):
            self.assertEqual(checkin.main([]), 1)

    def test_config_warnings_reach_the_report(self):
        sent = []

        def fake_checkin(entry, config, budget=None):
            entry.result = checkin.CheckinResult(domain="glados.cloud", code=checkin.CheckinStatus.SUCCESS)
            return entry.result

        config = self._config()
        config.load_warnings = ["config.json 含未知键 ['PUSHDEER_SENDKEY']"]

        with mock.patch.object(checkin, "Config", return_value=config), \
                mock.patch.object(checkin.CookieEntry, "checkin", fake_checkin), \
                mock.patch.object(checkin.PushService, "send", lambda svc, report: sent.append(report)):
            self.assertEqual(checkin.main([]), 0)

        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0].error, "")
        self.assertIn("PUSHDEER_SENDKEY", sent[0].warnings[0])
        # 告警不是失败：标题仍应是正常的签到统计，不能被写成「脚本执行出错」
        self.assertIn("成功 1", sent[0].title)
        self.assertNotIn("出错", sent[0].title)
        # 正文末尾仍要能看见告警，否则用户不会去改拼错的键
        self.assertIn("PUSHDEER_SENDKEY", sent[0].render())


class IfNotCheckedTest(unittest.TestCase):
    def setUp(self):
        self.calls = []

    def _config(self):
        config = checkin.Config.__new__(checkin.Config)
        config.accounts = checkin.Accounts([checkin.CookieEntry.build(1, "gld:sess=abc")])
        config.load_error = ""
        config.config_error = ""
        config.load_warnings = []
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
