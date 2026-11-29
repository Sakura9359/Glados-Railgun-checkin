import json
import os
import tempfile
import unittest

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

    def test_unknown_key_is_rejected_and_not_overwritten(self):
        self.write({"GLADOS_COOKIE": "typo"})
        c = Config({}, self.path)
        self.assertIn("未知键", c.load_error)
        # 账号层错误不得覆盖文件层错误
        self.assertIn("GLADOS_COOKIE", c.load_error)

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
        self.assertIn("config.json", c.load_error)


if __name__ == "__main__":
    unittest.main()
