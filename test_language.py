"""Language selection and translation coverage with no access to system firmware."""
import ast
from configparser import ConfigParser
from pathlib import Path
import string
import unittest

import ui_language as ui


ROOT = Path(__file__).resolve().parent


class LanguageTests(unittest.TestCase):
    def test_only_simplified(self):
        for item in ("zh_CN.UTF-8", "zh_SG", "zh-Hans", "ZH-Hans-CN", "zh-CHS", "zh-Hans-TW"):
            self.assertTrue(ui.is_simplified(item), item)
        for item in ("zh-Hant-CN", "zh_HK", "zh-TW", "zh-MO", "zh-CHT", "zh", "en-CN",
                     "C.UTF-8", "ja-JP", "fr", "", "zh_TW.UTF-8", "zh_CN@traditional"):
            self.assertFalse(ui.is_simplified(item), item)

    def test_locale_priority(self):
        env = dict(LANG="zh_CN.UTF-8")
        self.assertEqual(ui.linux_language(env), "zh_CN.UTF-8")
        env["LC_MESSAGES"] = "fr_FR.UTF-8"
        self.assertEqual(ui.linux_language(env), "fr_FR.UTF-8")
        env["LC_ALL"] = "zh_SG.UTF-8"
        self.assertEqual(ui.linux_language(env), "zh_SG.UTF-8")
        env["LANGUAGE"] = "zh_TW:zh_CN:en"
        self.assertEqual(ui.linux_language(env), "zh_TW")
        env["LC_ALL"] = "C"
        self.assertEqual(ui.linux_language(env), "C")
        self.assertFalse(ui.is_simplified(ui.linux_language({})))

    def test_messages(self):
        used = set()
        for filename in ("picker", "launcher", "bootmenu", "switch", "px13_wmi", "mok_enroll"):
            tree = ast.parse((ROOT / (filename + ".py")).read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr":
                    used.add(ast.literal_eval(node.args[0]))
        self.assertEqual(used, set(ui.ZH_CN))
        def placeholders(template):
            return [field[1:] for field in string.Formatter().parse(template) if field[1] is not None]
        for en, zh in ui.ZH_CN.items():
            self.assertNotRegex(en, "[一-鿿]")
            self.assertNotEqual(en, zh)
            self.assertEqual(placeholders(en), placeholders(zh), en)

    def test_launchers(self):
        for path in ROOT.glob("*.desktop"):
            parser = ConfigParser(interpolation=None)
            parser.read(path, encoding="utf-8")
            for section in parser.values():
                if "Name" in section:
                    self.assertNotRegex(section["Name"], "[一-鿿]")
                    self.assertEqual(section["Name[zh_CN]"], section["Name[zh_SG]"])
                    self.assertNotIn("Name[zh]", section)

    def test_module_name_in_both_languages(self):
        parser = ConfigParser(interpolation=None)
        parser.read(ROOT / "显存与系统切换-扩展.desktop", encoding="utf-8")
        action = parser["Desktop Action EnrollMOK"]
        self.assertEqual(ui.ZH_CN.get("Prepare ASUS WMI module"), "准备华硕 WMI 模块")
        self.assertEqual(action["Name"], "Prepare ASUS WMI module or enroll MOK certificate")
        self.assertEqual(action["Name[zh_CN]"], "准备华硕 WMI 模块或登记 MOK 公钥证书")
        self.assertIn('tr("Prepare ASUS WMI module")', (ROOT / "picker.py").read_text())
