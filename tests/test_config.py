import json
import os
import tempfile
import unittest

import checkin
from checkin import Config


class ConfigFileTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "config.json")

    def tearDown(self):
        self.dir.cleanup()

    def write(self, data, encoding="utf-8"):
        with open(self.path, "w", encoding=encoding) as f:
            json.dump(data, f, ensure_ascii=False)

    def test_env_wins_over_file(self):
        self.write({"PUSHPLUS_TOKEN": "from-file"})
        c = Config({"PUSHPLUS_TOKEN": "from-env"}, self.path)
        self.assertEqual(c.pushplus_token, "from-env")
        self.assertEqual(c.load_source, "env")

    def test_blank_env_falls_back_to_file(self):
        self.write({"PUSHPLUS_TOKEN": "from-file"})
        c = Config({"PUSHPLUS_TOKEN": "   "}, self.path)
        self.assertEqual(c.pushplus_token, "from-file")
        self.assertEqual(c.load_source, "file")

    def test_file_supplies_accounts(self):
        self.write({"GLADOS_COOKIES": [{"name": "主号", "cookie": "gld:sess=abc"}]})
        c = Config({}, self.path)
        self.assertEqual(len(c.accounts), 1)
        self.assertEqual(c.accounts.entries[0].name, "主号")
        self.assertEqual(c.load_error, "")
        self.assertEqual(c.load_source, "file")

    def test_missing_file_keeps_old_behaviour(self):
        c = Config({}, self.path)
        self.assertEqual(c.load_source, "none")
        self.assertIn("GLADOS_COOKIES", c.load_error)

    def test_env_accounts(self):
        c = Config({"GLADOS_COOKIES": '[{"cookie":"gld:sess=abc"}]'}, self.path)
        self.assertEqual(len(c.accounts), 1)
        self.assertEqual(c.load_source, "env")

    def test_invalid_json_sets_load_error_without_raising(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{ not json")
        c = Config({}, self.path)
        self.assertTrue(c.load_error)
        self.assertEqual(c.load_source, "none")

    def test_unknown_key_is_a_warning_and_other_values_still_load(self):
        # 回归：未知键曾经把整份文件拒收，导致插件密钥与账号一起丢失，而退出码仍是 0
        self.write({
            "GLADOS_COOKIES": [{"cookie": "gld:sess=abc"}],
            "PUSHPLUS_TOKEN": "tok",
            "GLADOS_VERBOSE": "true",
            "PUSHDEER_SENDKEY": "deer-key",
            "PUSHDEER_SENDKEY_TYPO": "oops",
        })
        c = Config({}, self.path)
        self.assertEqual(c.load_error, "")
        self.assertEqual(len(c.load_warnings), 1)
        self.assertIn("PUSHDEER_SENDKEY_TYPO", c.load_warnings[0])
        self.assertEqual(c.pushplus_token, "tok")
        self.assertEqual(c.push_key, "deer-key")
        self.assertEqual(len(c.accounts), 1)
        self.assertEqual(c.load_source, "file")

    def test_invalid_json_is_a_blocking_error(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{ not json")
        c = Config({}, self.path)
        self.assertTrue(c.config_error)
        self.assertEqual(c.load_warnings, [])
        self.assertEqual(c.accounts, checkin.Accounts())

    def test_bom_file_is_tolerated(self):
        with open(self.path, "w", encoding="utf-8-sig") as f:
            json.dump({"PUSHPLUS_TOKEN": "tok"}, f)
        c = Config({}, self.path)
        self.assertEqual(c.pushplus_token, "tok")

    def test_exchange_plan_from_file(self):
        self.write({"GLADOS_EXCHANGE_PLAN": "plan200"})
        c = Config({}, self.path)
        self.assertEqual(c.exchange_plan, "plan200")

    def test_null_value_means_unset(self):
        self.write({"PUSHPLUS_TOKEN": None})
        c = Config({}, self.path)
        self.assertEqual(c.pushplus_token, "")

    def test_top_level_must_be_object(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("[1, 2]")
        c = Config({}, self.path)
        self.assertIn("config.json", c.config_error)

    def test_broken_file_error_is_not_dropped_by_missing_accounts(self):
        # 回归：文件级错误不得被账号层错误覆盖（load_error 只追加）
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{ not json")
        c = Config({}, self.path)
        self.assertIn("config.json", c.load_error)
        self.assertIn("GLADOS_COOKIES", c.load_error)


if __name__ == "__main__":
    unittest.main()
