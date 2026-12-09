"""防止发布说明串入其他版本，或以空正文发版。"""
import unittest
from release_notes import release_notes


class ReleaseNotesTests(unittest.TestCase):
    def test_exact_version_and_nested_sections(self):
        content = "# 版本记录\n## 4.30.0（日期）\n其他\n## 4.3.0（日期）\n说明\n### 签到\n- 新功能\n## 4.2.0（日期）\n旧版\n"
        expected = "说明\n### 签到\n- 新功能\n"
        self.assertEqual(release_notes(content, "v4.3.0"), expected)
        self.assertEqual(release_notes(content, "4.3.0"), expected)

    def test_last_entry(self):
        self.assertEqual(release_notes("## 4.3.0\n最后一版", "v4.3.0"), "最后一版\n")

    def test_missing_duplicate_empty_or_invalid_version(self):
        for content, tag in [
            ("## 4.30.0\n其他", "v4.3.0"),
            ("## 4.3.0\n甲\n## 4.3.0\n乙", "v4.3.0"),
            ("## 4.3.0\n\n## 4.2.0\n旧版", "v4.3.0"),
            ("## 4.3.0\n新版", "v4.3"),
        ]:
            with self.subTest(content=content, tag=tag), self.assertRaises(ValueError):
                release_notes(content, tag)


if __name__ == "__main__":
    unittest.main()
