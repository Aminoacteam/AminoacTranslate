"""AminoacTranslate 核心模块单元测试（兼容 unittest 与 pytest）。"""
import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import core.history as history_mod
from core.file_io import (
    DOCX_SUPPORT,
    PDF_EXPORT_SUPPORT,
    PDF_SUPPORT,
    batch_translate_files,
    create_zip_from_files,
    export_docx,
    export_pdf,
    process_file,
    process_file_to_text,
    read_pdf,
    read_word,
    supported_extensions,
    translate_docx_to_docx,
    translate_pdf_to_pdf,
)
from core.history import (
    HistoryRecord,
    export_history,
    load_history,
    prune_history,
    save_history,
)
from core.settings import load_settings, save_settings
from core.subtitle import is_subtitle_file, translate_srt, translate_vtt
from core.translate import (
    TONE_STYLES,
    detect_and_translate,
    export_breakdown,
    export_custom_dict,
    format_breakdown,
    import_custom_dict,
    reload_custom_dict,
    reverse_aminoac_to_pinyin,
    reverse_pinyin_translation,
    save_custom_dict,
    split_long_text,
    translate_breakdown,
    translate_with_punctuation,
)


class TestTranslate(unittest.TestCase):
    def test_empty_input(self):
        for style in TONE_STYLES:
            self.assertEqual(detect_and_translate("", style), "")
            self.assertEqual(detect_and_translate("   \n  ", style), "")

    def test_basic_styles(self):
        self.assertEqual(detect_and_translate("你好世界", TONE_STYLES[0]), "Èijìhs oǎhǐn")
        self.assertEqual(detect_and_translate("你好世界", TONE_STYLES[1]), "4eij4ihs o3ah3in")
        self.assertEqual(detect_and_translate("你好世界", TONE_STYLES[2]), "Eijihs oahin")

    def test_comma_and_no_terminal_punctuation(self):
        self.assertEqual(detect_and_translate("你好,世界", TONE_STYLES[2]), "Eijihs, oahin")
        self.assertTrue(detect_and_translate("今天天气不错，我们走吧", TONE_STYLES[2]))

    def test_multi_sentence_and_paragraphs(self):
        out = translate_with_punctuation("你好，世界。今天很好！", TONE_STYLES[2])
        self.assertIn("！", out)
        self.assertIn("。", out)

        para_out = detect_and_translate("你好世界\n今天很好", TONE_STYLES[2])
        self.assertEqual(len(para_out.splitlines()), 2)

    def test_custom_dict_default_and_override(self):
        self.assertEqual(detect_and_translate("4", TONE_STYLES[2]), "Hello")
        self.assertEqual(detect_and_translate("4 3", TONE_STYLES[2]), "World Hello")
        self.assertEqual(
            reverse_pinyin_translation("自定义词", TONE_STYLES[2], custom_dict={"自定义词": "Custom"}),
            "Custom",
        )

    def test_split_long_text_no_empty_segments(self):
        text = "这是一段没有标点但是非常非常非常非常非常非常非常非常非常非常长的句子"
        segments = split_long_text(text, max_length=10)
        self.assertTrue(segments)
        self.assertNotIn("", segments)
        self.assertEqual("".join(segments), text)
        self.assertTrue(all(len(s) <= 10 for s in segments))

    def test_translation_options(self):
        # keep_ascii: 保留英文/数字原样
        out_keep = detect_and_translate(
            "你好 Python 2026", TONE_STYLES[2], custom_dict={}, options={"keep_ascii": True}
        )
        self.assertIn("Python", out_keep)
        self.assertIn("2026", out_keep)

        # 关闭词序/句序反转与首字母大写
        out_forward = detect_and_translate(
            "你好。世界！",
            TONE_STYLES[2],
            custom_dict={},
            options={
                "reverse_word_order": False,
                "reverse_sentence_order": False,
                "auto_capitalize": False,
            },
        )
        self.assertEqual(out_forward, "oahin。 eijihs！")

        out_trimmed = detect_and_translate(
            "你好，世界。",
            TONE_STYLES[2],
            custom_dict={},
            options={"trim_punct_space": True},
        )
        self.assertEqual(out_trimmed, "Eijihs，oahin。")

        out_ascii_punct = detect_and_translate(
            "你好，世界！",
            TONE_STYLES[2],
            custom_dict={},
            options={"trim_punct_space": True, "normalize_ascii_punct": True},
        )
        self.assertEqual(out_ascii_punct, "Eijihs,oahin!")

    def test_paired_brackets_and_quotes_preserved(self):
        self.assertEqual(
            detect_and_translate("测试（你好）", TONE_STYLES[2], custom_dict={}),
            "（oahin） ihsec",
        )
        self.assertEqual(
            detect_and_translate(
                "测试（Python）！",
                TONE_STYLES[2],
                custom_dict={},
                options={"keep_ascii": True},
            ),
            "（Python） ihsec！",
        )
        self.assertEqual(
            detect_and_translate("《你好》【世界】", TONE_STYLES[2], custom_dict={}),
            "【eijihs】 《oahin》",
        )
        self.assertEqual(
            detect_and_translate(
                "（你好）",
                TONE_STYLES[2],
                custom_dict={},
                options={"reverse_word_order": False},
            ),
            "（oahin）",
        )
        # 逆向还原括号方向同样正确（默认汉字与纯拼音双模式均验证）
        self.assertEqual(
            reverse_aminoac_to_pinyin("（oahin） ihsec。", TONE_STYLES[2], custom_dict={}),
            "测试（你好）。",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                "（oahin） ihsec。",
                TONE_STYLES[2],
                custom_dict={},
                options={"pinyin_to_hanzi": False},
            ),
            "ceshi （nihao）。",
        )


class TestFileIO(unittest.TestCase):
    def test_process_utf8_and_gb18030_txt(self):
        with tempfile.TemporaryDirectory() as td:
            utf8_path = os.path.join(td, "utf8.txt")
            gb_path = os.path.join(td, "gb18030.txt")
            with open(utf8_path, "w", encoding="utf-8") as f:
                f.write("你好，世界。\n4 3\n")
            with open(gb_path, "w", encoding="gb18030") as f:
                f.write("阿米诺斯语测试。\n")

            self.assertEqual(process_file(utf8_path, TONE_STYLES[2]), ["Eijihs， oahin。", "World Hello"])
            self.assertEqual(process_file(gb_path, TONE_STYLES[2]), ["Ihsec uy isounim a。"])

    @unittest.skipUnless(DOCX_SUPPORT, "python-docx not installed")
    def test_export_docx_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            docx_path = os.path.join(td, "out.docx")
            export_docx("第一段内容\n\n第二段内容", docx_path)
            self.assertEqual(read_word(docx_path), ["第一段内容", "第二段内容"])

    @unittest.skipUnless(DOCX_SUPPORT, "python-docx not installed")
    def test_translate_docx_to_docx_preserves_style_and_tables(self):
        from docx import Document

        with tempfile.TemporaryDirectory() as td:
            src_path = os.path.join(td, "src.docx")
            dst_path = os.path.join(td, "dst.docx")

            doc = Document()
            p = doc.add_paragraph()
            run = p.add_run("你好世界")
            run.bold = True
            table = doc.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "4 3"
            table.cell(0, 1).text = "今天很好！"
            doc.save(src_path)

            translate_docx_to_docx(src_path, dst_path, TONE_STYLES[2])

            out = Document(dst_path)
            self.assertEqual(out.paragraphs[0].text, "Eijihs oahin")
            self.assertTrue(out.paragraphs[0].runs[0].bold)
            self.assertEqual(out.tables[0].cell(0, 0).text, "World Hello")
            self.assertIn("！", out.tables[0].cell(0, 1).text)

    @unittest.skipUnless(PDF_SUPPORT, "pdfplumber not installed")
    def test_process_real_chinese_pdf_fixture(self):
        pdf_path = os.path.join(PROJECT_ROOT, "tests", "fixtures", "sample_zh.pdf")
        lines = read_pdf(pdf_path)
        self.assertGreaterEqual(len(lines), 5)
        self.assertTrue(any("第一页" in line for line in lines))
        self.assertTrue(any("第二页" in line for line in lines))

        translated = process_file_to_text(
            pdf_path, TONE_STYLES[2], options={"keep_ascii": True}
        )
        self.assertIn("Python", translated)
        self.assertIn("2026", translated)
        self.assertIn("World Hello", translated)
        self.assertIn("pdfplumber", translated)

    @unittest.skipUnless(PDF_SUPPORT and PDF_EXPORT_SUPPORT, "pdfplumber or reportlab not installed")
    def test_export_pdf_roundtrip_cjk_and_tones(self):
        import pdfplumber

        with tempfile.TemporaryDirectory() as td:
            pdf_out = os.path.join(td, "exported.pdf")
            # 覆盖 msyh.ttc 缺失的大写带声调字符 Ǎ Ī Ǐ Ǒ Ǔ Ǖ Ǘ Ǚ Ǜ
            export_pdf("阿米诺斯语测试。\n\nǍmnàul Ī Ǐ Ǒ Ǔ Ǖ Ǘ Ǚ Ǜ Èijìhs oǎhǐn！", pdf_out)
            self.assertTrue(os.path.exists(pdf_out))
            self.assertGreater(os.path.getsize(pdf_out), 1000)
            extracted = read_pdf(pdf_out)
            self.assertTrue(any("阿米诺斯" in line for line in extracted), extracted)
            self.assertTrue(any("Ǎmnàul" in line for line in extracted), extracted)

            # 按页翻译应保留原 PDF 分页数（sample_zh.pdf 为 2 页）
            src_pdf = os.path.join(PROJECT_ROOT, "tests", "fixtures", "sample_zh.pdf")
            paged_out = os.path.join(td, "paged.pdf")
            translate_pdf_to_pdf(src_pdf, paged_out, TONE_STYLES[0], options={"keep_ascii": True})
            with pdfplumber.open(paged_out) as pdf:
                self.assertEqual(len(pdf.pages), 2)

    def test_batch_translate_files_mixed_and_partial_failure(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = os.path.join(td, "out")
            txt_path = os.path.join(td, "a.txt")
            srt_path = os.path.join(td, "b.srt")
            missing_path = os.path.join(td, "missing.txt")

            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("4 3\n")
            with open(srt_path, "w", encoding="utf-8") as f:
                f.write("1\n00:00:01,000 --> 00:00:02,000\n你好世界\n")

            inputs = [txt_path, srt_path, missing_path]
            if DOCX_SUPPORT:
                docx_path = os.path.join(td, "c.docx")
                export_docx("你好世界", docx_path)
                inputs.append(docx_path)

            progress_calls = []
            summary = batch_translate_files(
                inputs,
                out_dir,
                TONE_STYLES[2],
                progress_callback=lambda i, t, n: progress_calls.append((i, t, n)),
            )

            expected_ok = 3 if DOCX_SUPPORT else 2
            self.assertEqual(len(summary["succeeded"]), expected_ok)
            self.assertEqual(len(summary["failed"]), 1)
            self.assertEqual(len(progress_calls), len(inputs))

            # 验证输出文件扩展名与内容
            out_names = {os.path.basename(dst) for _, dst in summary["succeeded"]}
            self.assertIn("a_aminoac.txt", out_names)
            self.assertIn("b_aminoac.srt", out_names)
            if DOCX_SUPPORT:
                self.assertIn("c_aminoac.docx", out_names)
                self.assertEqual(
                    read_word(os.path.join(out_dir, "c_aminoac.docx")),
                    ["Eijihs oahin"],
                )
            with open(os.path.join(out_dir, "a_aminoac.txt"), "r", encoding="utf-8") as f:
                self.assertEqual(f.read().strip(), "World Hello")
            with open(os.path.join(out_dir, "b_aminoac.srt"), "r", encoding="utf-8") as f:
                self.assertIn("00:00:01,000 --> 00:00:02,000\nEijihs oahin", f.read())

    def test_create_zip_from_files(self):
        import zipfile

        with tempfile.TemporaryDirectory() as td:
            f1 = os.path.join(td, "one.txt")
            d2 = os.path.join(td, "sub")
            os.makedirs(d2)
            f2 = os.path.join(d2, "one.txt")
            zip_path = os.path.join(td, "archive.zip")
            with open(f1, "w", encoding="utf-8") as f:
                f.write("first")
            with open(f2, "w", encoding="utf-8") as f:
                f.write("second")

            create_zip_from_files([f1, f2], zip_path)
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = sorted(zf.namelist())
                self.assertEqual(names, ["one.txt", "one_2.txt"])
                self.assertEqual(zf.read("one.txt").decode("utf-8"), "first")
                self.assertEqual(zf.read("one_2.txt").decode("utf-8"), "second")


class TestHistory(unittest.TestCase):
    def test_save_and_load_preserves_timestamp_and_full_text(self):
        orig_dir, orig_file = history_mod.HISTORY_DIR, history_mod.HISTORY_FILE
        with tempfile.TemporaryDirectory() as td:
            history_mod.HISTORY_DIR = td
            history_mod.HISTORY_FILE = os.path.join(td, "translation_history.json")
            try:
                long_text = "这是一段超过三十个字符的非常非常非常非常非常非常长的历史记录文本"
                rec = HistoryRecord(long_text, "输出内容", TONE_STYLES[0], timestamp="2025-01-02 03:04:05")
                save_history([rec])

                loaded = load_history()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].timestamp, "2025-01-02 03:04:05")
                self.assertEqual(loaded[0].input, long_text)
                self.assertEqual(loaded[0].output, "输出内容")
                self.assertEqual(loaded[0].style, "古韵")
            finally:
                history_mod.HISTORY_DIR = orig_dir
                history_mod.HISTORY_FILE = orig_file

    def test_load_corrupted_json_returns_empty(self):
        orig_dir, orig_file = history_mod.HISTORY_DIR, history_mod.HISTORY_FILE
        with tempfile.TemporaryDirectory() as td:
            history_mod.HISTORY_DIR = td
            history_mod.HISTORY_FILE = os.path.join(td, "broken.json")
            with open(history_mod.HISTORY_FILE, "w", encoding="utf-8") as f:
                f.write("{invalid json")
            try:
                self.assertEqual(load_history(), [])
            finally:
                history_mod.HISTORY_DIR = orig_dir
                history_mod.HISTORY_FILE = orig_file

    def test_resolve_history_dir_uses_flet_storage(self):
        orig_env = os.environ.get("FLET_APP_STORAGE_DATA")
        try:
            os.environ["FLET_APP_STORAGE_DATA"] = "/tmp/flet_storage_test"
            self.assertEqual(history_mod._resolve_history_dir(), "/tmp/flet_storage_test")
        finally:
            if orig_env is None:
                os.environ.pop("FLET_APP_STORAGE_DATA", None)
            else:
                os.environ["FLET_APP_STORAGE_DATA"] = orig_env

    def test_export_history_json_csv_txt(self):
        import json as _json

        records = [HistoryRecord("你好", "Oahin", "无声调", timestamp="2026-12-23 12:00:00")]
        with tempfile.TemporaryDirectory() as td:
            jp = os.path.join(td, "h.json")
            cp = os.path.join(td, "h.csv")
            tp = os.path.join(td, "h.txt")
            export_history(records, jp)
            export_history(records, cp)
            export_history(records, tp)

            with open(jp, "r", encoding="utf-8") as f:
                data = _json.load(f)
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]["input"], "你好")

            with open(cp, "r", encoding="utf-8-sig") as f:
                csv_text = f.read()
            self.assertIn("时间,风格,原文,译文", csv_text)
            self.assertIn("你好", csv_text)

            with open(tp, "r", encoding="utf-8") as f:
                txt_text = f.read()
            self.assertIn("2026-12-23 12:00:00", txt_text)

    def test_history_pin_and_prune(self):
        orig_dir, orig_file = history_mod.HISTORY_DIR, history_mod.HISTORY_FILE
        with tempfile.TemporaryDirectory() as td:
            history_mod.HISTORY_DIR = td
            history_mod.HISTORY_FILE = os.path.join(td, "pinned.json")
            try:
                r1 = HistoryRecord("旧1", "o1", "无声调", pinned=False)
                r2 = HistoryRecord("重要", "imp", "古韵", pinned=True)
                r3 = HistoryRecord("新2", "n2", "无声调", pinned=False)
                pruned = prune_history([r1, r2, r3], max_history=1)
                self.assertEqual([r.input for r in pruned], ["重要", "旧1"])
                save_history(pruned)
                loaded = load_history()
                self.assertTrue(loaded[0].pinned)
                self.assertEqual(loaded[0].input, "重要")
                self.assertFalse(loaded[1].pinned)
            finally:
                history_mod.HISTORY_DIR = orig_dir
                history_mod.HISTORY_FILE = orig_file


class TestPlatformCompatibility(unittest.TestCase):
    def test_supported_extensions_always_includes_txt_and_subtitles(self):
        exts = supported_extensions()
        self.assertIn("txt", exts)
        self.assertIn("srt", exts)
        self.assertIn("vtt", exts)

    def test_audio_module_imports_cleanly_without_desktop_deps(self):
        import core.audio as audio_mod

        self.assertIsInstance(audio_mod.TTS_AVAILABLE, bool)

    def test_chinese_voice_detection_windows_and_macos(self):
        from types import SimpleNamespace
        from core.audio import _is_chinese_voice

        self.assertTrue(_is_chinese_voice(SimpleNamespace(name="Microsoft Huihui Desktop", languages=[])))
        self.assertTrue(_is_chinese_voice(SimpleNamespace(name="Tingting", languages=[])))
        self.assertTrue(_is_chinese_voice(SimpleNamespace(name="Samantha", languages=[b"zh_CN"])))
        self.assertFalse(_is_chinese_voice(SimpleNamespace(name="Alex", languages=["en_US"])))

    def test_app_icons_exist(self):
        for rel in ("assets/icon.png", "assets/icon.ico", "assets/icon.icns"):
            self.assertTrue(os.path.exists(os.path.join(PROJECT_ROOT, rel)), rel)

    def test_version_single_source_matches_pyproject(self):
        import re
        from core.version import APP_VERSION, read_app_version

        with open(os.path.join(PROJECT_ROOT, "pyproject.toml"), "r", encoding="utf-8") as f:
            match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', f.read())
        self.assertIsNotNone(match)
        self.assertEqual(APP_VERSION, match.group(1))
        self.assertEqual(read_app_version(os.path.join(PROJECT_ROOT, "nonexistent.toml")), APP_VERSION)

    def test_pyproject_declares_android_scheme_a_deps(self):
        with open(os.path.join(PROJECT_ROOT, "pyproject.toml"), "r", encoding="utf-8") as f:
            text = f.read()
        self.assertIn("flet-audio", text)
        self.assertIn("pyjnius; sys_platform == 'android'", text)

    def test_audio_helpers_safe_signature(self):
        from core.audio import get_audio_backend, list_tts_voices, synthesize_audio

        self.assertIn(get_audio_backend(), ("desktop", "android_tts", "gtts", "none"))
        self.assertIsInstance(list_tts_voices(), list)
        with self.assertRaises(ValueError):
            synthesize_audio("   ", os.path.join(tempfile.gettempdir(), "unused.wav"))

    def test_pure_python_reverse_wav_file(self):
        import struct
        import wave
        from core.mobile_audio import _rate_to_android_scale, reverse_wav_file

        self.assertEqual(_rate_to_android_scale(100), 0.62)
        self.assertEqual(_rate_to_android_scale(160), 1.0)
        self.assertEqual(_rate_to_android_scale(260), 1.6)

        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src.wav")
            rev = os.path.join(td, "rev.wav")
            restored = os.path.join(td, "restored.wav")
            samples = [100, -200, 300, -400, 500]
            with wave.open(src, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(struct.pack("<5h", *samples))

            reverse_wav_file(src, rev)
            with wave.open(rev, "rb") as wf:
                rev_samples = list(struct.unpack("<5h", wf.readframes(5)))
            self.assertEqual(rev_samples, samples[::-1])

            reverse_wav_file(rev, restored)
            with wave.open(restored, "rb") as wf:
                back_samples = list(struct.unpack("<5h", wf.readframes(5)))
            self.assertEqual(back_samples, samples)


class TestSubtitle(unittest.TestCase):
    def test_translate_srt_preserves_structure(self):
        srt = (
            "1\n"
            "00:00:01,000 --> 00:00:03,500\n"
            "你好世界\n"
            "今天很好！\n\n"
            "2\n"
            "00:00:04,000 --> 00:00:06,000\n"
            "4 3\n"
        )
        out = translate_srt(srt, TONE_STYLES[2])
        self.assertIn("1\n00:00:01,000 --> 00:00:03,500\nEijihs oahin\n", out)
        self.assertIn("2\n00:00:04,000 --> 00:00:06,000\nWorld Hello\n", out)
        self.assertIn("！", out)

    def test_translate_vtt_preserves_header_note_and_settings(self):
        vtt = (
            "WEBVTT\n\n"
            "NOTE 这是一条注释，不应被翻译\n\n"
            "cue-1\n"
            "00:00.000 --> 00:02.000 align:start position:10%\n"
            "你好世界\n"
        )
        out = translate_vtt(vtt, TONE_STYLES[2])
        self.assertTrue(out.startswith("WEBVTT\n\n"))
        self.assertIn("NOTE 这是一条注释，不应被翻译", out)
        self.assertIn("cue-1\n00:00.000 --> 00:02.000 align:start position:10%\nEijihs oahin\n", out)

    def test_process_file_to_text_subtitle(self):
        with tempfile.TemporaryDirectory() as td:
            srt_path = os.path.join(td, "sample.srt")
            with open(srt_path, "w", encoding="utf-8") as f:
                f.write("1\n00:00:01,000 --> 00:00:02,000\n4 3\n")
            self.assertTrue(is_subtitle_file(srt_path))
            self.assertEqual(
                process_file_to_text(srt_path, TONE_STYLES[2]),
                "1\n00:00:01,000 --> 00:00:02,000\nWorld Hello\n",
            )


class TestCustomDictPersistence(unittest.TestCase):
    def test_save_and_reload_custom_dict(self):
        with tempfile.TemporaryDirectory() as td:
            dict_path = os.path.join(td, "custom_dict.json")
            save_custom_dict({"测试词": "TestOut", "  ": "Ignored"}, file_path=dict_path)
            loaded = reload_custom_dict(file_path=dict_path)
            self.assertEqual(loaded, {"测试词": "TestOut"})
            self.assertEqual(
                detect_and_translate("测试词", TONE_STYLES[2], custom_dict=loaded),
                "TestOut",
            )

    def test_export_and_import_custom_dict_json_and_csv(self):
        with tempfile.TemporaryDirectory() as td:
            json_path = os.path.join(td, "dict.json")
            csv_path = os.path.join(td, "dict.csv")
            target_path = os.path.join(td, "target.json")

            export_custom_dict(json_path, custom_dict={"甲": "Alpha", "乙": "Beta"})
            export_custom_dict(csv_path, custom_dict={"丙": "Gamma"})

            replaced = import_custom_dict(json_path, merge=False, target_path=target_path)
            self.assertEqual(replaced, {"甲": "Alpha", "乙": "Beta"})

            merged = import_custom_dict(csv_path, merge=True, target_path=target_path)
            self.assertEqual(merged, {"甲": "Alpha", "乙": "Beta", "丙": "Gamma"})


class TestCommunityDict(unittest.TestCase):
    def test_local_dicts_index_and_files_valid(self):
        import json as _json
        from core.community_dict import (
            _validate_pack_filename,
            load_local_community_index,
            merge_community_dict_entries,
            normalize_community_entries,
        )

        packs = load_local_community_index()
        self.assertGreaterEqual(len(packs), 2)
        pack_ids = {p["id"] for p in packs}
        self.assertIn("aminoac", pack_ids)
        self.assertIn("saloye", pack_ids)

        dicts_dir = os.path.join(PROJECT_ROOT, "dicts")
        # 废弃示例词库已移除
        self.assertFalse(os.path.exists(os.path.join(dicts_dir, "default.json")))
        self.assertFalse(os.path.exists(os.path.join(dicts_dir, "common_phrases.json")))

        for pack in packs:
            fname = _validate_pack_filename(pack["file"])
            fpath = os.path.join(dicts_dir, fname)
            self.assertTrue(os.path.exists(fpath), fpath)
            with open(fpath, "r", encoding="utf-8") as f:
                data = _json.load(f)
            self.assertIsInstance(data, dict)
            self.assertEqual(len(data), pack["count"])
            normalized = normalize_community_entries(data)
            self.assertEqual(len(normalized), pack["count"])
            self.assertTrue(all(isinstance(v, str) and v for v in normalized.values()))

        # 防路径穿越
        for bad in ("../secret.json", "a/b.json", "foo.txt", ""):
            with self.assertRaises(ValueError):
                _validate_pack_filename(bad)

        # 合并到本地临时词典
        with tempfile.TemporaryDirectory() as td:
            target = os.path.join(td, "custom_dict.json")
            save_custom_dict({"现有": "Keep"}, file_path=target)
            merged = merge_community_dict_entries({"新词": "New"}, target_path=target)
            self.assertEqual(merged, {"现有": "Keep", "新词": "New"})


class TestReverseAndBreakdown(unittest.TestCase):
    def test_reverse_aminoac_to_pinyin_and_dict(self):
        aminoac = detect_and_translate("你好，世界。", TONE_STYLES[2], custom_dict={})
        self.assertEqual(
            reverse_aminoac_to_pinyin(aminoac, TONE_STYLES[2], custom_dict={}),
            "你好，世界。",
        )
        restored = reverse_aminoac_to_pinyin(
            aminoac, TONE_STYLES[2], custom_dict={}, options={"pinyin_to_hanzi": False}
        )
        self.assertEqual(restored, "nihao， shijie。")

        aminoac_dict = detect_and_translate("4 3", TONE_STYLES[2], custom_dict={"4": "Hello", "3": "World"})
        restored_dict = reverse_aminoac_to_pinyin(
            aminoac_dict, TONE_STYLES[2], custom_dict={"4": "Hello", "3": "World"}
        )
        self.assertEqual(restored_dict, "4 3")

    def test_translate_breakdown_sources(self):
        rows = translate_breakdown(
            "4，你好 Python",
            TONE_STYLES[2],
            custom_dict={"4": "Hello"},
            options={"keep_ascii": True},
        )
        by_word = {r["word"]: r for r in rows}
        self.assertEqual(by_word["4"]["source"], "dict")
        self.assertEqual(by_word["4"]["result"], "Hello")
        self.assertEqual(by_word["，"]["source"], "punct")
        self.assertEqual(by_word["Python"]["source"], "ascii")
        self.assertEqual(by_word["你好"]["source"], "pinyin")
        self.assertEqual(by_word["你好"]["result"], "oahin")

    def test_format_and_export_breakdown(self):
        rows = translate_breakdown("4 你好", TONE_STYLES[2], custom_dict={"4": "Hello"})
        md = format_breakdown(rows, fmt="md")
        self.assertIn("| 分词 | 拼音 | 结果 | 来源 |", md)
        self.assertIn("| 4 | - | Hello | 词典 |", md)
        txt = format_breakdown(rows, fmt="txt")
        self.assertIn("你好\tnihao\toahin\t拼音", txt)

        with tempfile.TemporaryDirectory() as td:
            md_path = os.path.join(td, "b.md")
            txt_path = os.path.join(td, "b.txt")
            export_breakdown(rows, md_path)
            export_breakdown(rows, txt_path)
            with open(md_path, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), md)
            with open(txt_path, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), txt)


class TestSettingsPersistence(unittest.TestCase):
    def test_save_and_load_settings_with_bounds(self):
        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, "settings.json")
            save_settings(
                {
                    "tone_style": "音韵",
                    "theme_mode": "dark",
                    "mode": "to_pinyin",
                    "max_history": 9999,
                    "options": {"keep_ascii": True, "auto_capitalize": False},
                    "tts_voice_id": "voice-1",
                    "tts_rate": 50,
                    "tts_reverse": False,
                    "onboarding_completed": True,
                },
                path=sp,
            )
            loaded = load_settings(path=sp)
            self.assertEqual(loaded["tone_style"], "音韵")
            self.assertEqual(loaded["theme_mode"], "dark")
            self.assertEqual(loaded["mode"], "to_pinyin")
            self.assertEqual(loaded["max_history"], 500)
            self.assertEqual(loaded["tts_rate"], 100)
            self.assertFalse(loaded["tts_reverse"])
            self.assertTrue(loaded["onboarding_completed"])
            self.assertTrue(loaded["options"]["keep_ascii"])
            self.assertFalse(loaded["options"]["auto_capitalize"])
            self.assertTrue(loaded["options"]["reverse_word_order"])

    def test_load_corrupted_settings_falls_back(self):
        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, "broken.json")
            with open(sp, "w", encoding="utf-8") as f:
                f.write("{broken")
            loaded = load_settings(path=sp)
            self.assertEqual(loaded["theme_mode"], "light")
            self.assertEqual(loaded["mode"], "to_aminoac")


class TestSaloye(unittest.TestCase):
    def setUp(self):
        from core.translate import is_saloye_style

        self.saloye_style = next(s for s in TONE_STYLES if is_saloye_style(s))

    def test_saloye_lexicon_numerals_months_and_proper_nouns(self):
        self.assertEqual(self.saloye_style.name, "撒罗耶语")
        self.assertEqual(detect_and_translate("海境", self.saloye_style, custom_dict={}), "Hoikim")
        self.assertEqual(detect_and_translate("布津市", self.saloye_style, custom_dict={}), "Bukinh")
        self.assertEqual(detect_and_translate("里撒尼", self.saloye_style, custom_dict={}), "Lisamin")
        self.assertEqual(detect_and_translate("额穆山", self.saloye_style, custom_dict={}), "Tagh Ngemuw")
        self.assertEqual(detect_and_translate("堡安·伊巴什维格", self.saloye_style, custom_dict={}), "Boan Ibashwig")
        self.assertEqual(detect_and_translate("术伊", self.saloye_style, custom_dict={}), "Shuyeh")
        # 阿米诺斯核心词典中的多字及含间隔号专名在合并到 custom_dict 后应能完整命中
        from core.community_dict import load_aminoac_core_dict
        am_core = load_aminoac_core_dict()
        self.assertEqual(
            detect_and_translate("堡安·伊巴什维格与布津市", TONE_STYLES[2], custom_dict=am_core),
            "Bukinh uy Boan Ibashwig",
        )
        self.assertEqual(detect_and_translate("海境理工大学", self.saloye_style, custom_dict={}), "TUH")
        self.assertEqual(detect_and_translate("湖神庙", self.saloye_style, custom_dict={}), "Bagh Kol")
        self.assertEqual(detect_and_translate("1月", self.saloye_style, custom_dict={}), "Yibam")
        self.assertEqual(detect_and_translate("10月", self.saloye_style, custom_dict={}), "Yehnesh")
        self.assertEqual(detect_and_translate("万", self.saloye_style, custom_dict={}), "Tuman")
        self.assertEqual(detect_and_translate("三", self.saloye_style, custom_dict={}), "Som")
        # 第一通道自动词根构词（中心语前置 / OV；方案A：仅句首与专名大写）
        self.assertEqual(detect_and_translate("白云", self.saloye_style, custom_dict={}), "Bulut haq")
        self.assertEqual(detect_and_translate("青山", self.saloye_style, custom_dict={}), "Tagh kok")
        self.assertEqual(detect_and_translate("红花", self.saloye_style, custom_dict={}), "Gul qizil")
        self.assertEqual(detect_and_translate("大湖", self.saloye_style, custom_dict={}), "Kol vulugh")
        self.assertEqual(detect_and_translate("春雨", self.saloye_style, custom_dict={}), "Yaghmur vahar")
        self.assertEqual(detect_and_translate("古树", self.saloye_style, custom_dict={}), "Yighach kohan")
        self.assertEqual(detect_and_translate("新书", self.saloye_style, custom_dict={}), "Kitab yangi")
        self.assertEqual(detect_and_translate("开门", self.saloye_style, custom_dict={}), "Duvar hach")
        self.assertEqual(detect_and_translate("吃鱼", self.saloye_style, custom_dict={}), "Mahig xur")
        self.assertEqual(detect_and_translate("古石门", self.saloye_style, custom_dict={}), "Duvar tash kohan")
        # 非字面/未收录双字词不应被误拆，仍走第二通道归正
        self.assertEqual(detect_and_translate("花椒", self.saloye_style, custom_dict={}), "Voaj'auh")
        self.assertEqual(
            detect_and_translate("572.9 万", self.saloye_style, custom_dict={}, options={"keep_ascii": True}),
            "Tuman 572.9",
        )
        # 自定义词典优先级高于内置撒语词典
        self.assertEqual(
            detect_and_translate("海境", self.saloye_style, custom_dict={"海境": "CustomHoikim"}),
            "CustomHoikim",
        )

    def test_saloye_orthography_rules_and_ellipsis(self):
        from core.saloye import pinyin_to_saloye_word

        # -uan 圆唇同化 -> mau-，非 -uan 保留 n
        self.assertEqual(pinyin_to_saloye_word("正暖")[0], "maun'ngezh")
        self.assertEqual(pinyin_to_saloye_word("官方")[0], "ngaf'maug")
        self.assertEqual(pinyin_to_saloye_word("入城")[0], "ngech'ur")
        self.assertEqual(pinyin_to_saloye_word("暂停")[0], "ngit'naz")
        self.assertEqual(pinyin_to_saloye_word("降水")[0], "yush'ngaij")
        # 省略号自动转英文三点 ...
        out = detect_and_translate("正在展卷……", self.saloye_style, custom_dict={})
        self.assertIn("...", out)
        self.assertNotIn("……", out)
        self.assertIn("Nauj'nazh", out)

    def test_saloye_ipa_and_breakdown(self):
        from core.saloye import saloye_to_ipa

        self.assertEqual(saloye_to_ipa("Hoikim"), "[hoj.ˈkim]")
        self.assertEqual(saloye_to_ipa("Aminoac"), "[a.mi.ˈno.aʃ]")
        self.assertEqual(saloye_to_ipa("Bagh Kol"), "[baɣ kol]")
        self.assertEqual(saloye_to_ipa("Ngozh'ey'naf"), "[ŋodʒ.ʔejʔ.ˈnaf]")
        self.assertEqual(saloye_to_ipa("maun'ngezh"), "[mawnʔ.ˈŋedʒ]")

        rows = translate_breakdown("在湖神庙喝蜜茶", self.saloye_style, custom_dict={})
        by_word = {r["word"]: r for r in rows}
        self.assertEqual(by_word["湖神庙"]["result"], "Bagh Kol")
        self.assertEqual(by_word["湖神庙"]["source"], "sl_op")
        self.assertEqual(by_word["湖神庙"]["pinyin"], "[baɣ kol]")
        self.assertEqual(by_word["喝"]["result"], "yich")
        self.assertEqual(by_word["蜜茶"]["result"], "chay mir")

        md = format_breakdown(rows, fmt="md")
        self.assertIn("古波斯", md)
        self.assertIn("古突厥", md)

    def test_saloye_reverse_and_batch_suffix(self):
        restored = reverse_aminoac_to_pinyin(
            "Chay Yich Bagh Kol yiaz", self.saloye_style, custom_dict={}
        )
        self.assertIn("湖神庙", restored)
        self.assertIn("茶", restored)
        self.assertIn("喝", restored)

        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "note.txt")
            out_dir = os.path.join(td, "out")
            with open(src, "w", encoding="utf-8") as f:
                f.write("海境与术伊\n")
            summary = batch_translate_files([src], out_dir, self.saloye_style, custom_dict={})
            self.assertEqual(len(summary["succeeded"]), 1)
            dst = summary["succeeded"][0][1]
            self.assertTrue(os.path.basename(dst).endswith("_saloye.txt"))
            with open(dst, "r", encoding="utf-8") as f:
                self.assertEqual(f.read().strip(), "Shuyeh eh Hoikim")

    def test_saloye_sapi_xml_and_speech_text(self):
        from types import SimpleNamespace
        from core.audio import (
            TTS_AVAILABLE,
            _is_english_voice,
            _is_us_english_voice,
            _sapi_xml_to_fallback_text,
            synthesize_audio,
        )
        from core.saloye import saloye_to_sapi_xml, saloye_to_speech_text

        xml = saloye_to_sapi_xml("Hoikim, Shahr zi Tagh eh Hav")
        self.assertIn('<pron sym="h oy - k iy 1 m"/>', xml)
        self.assertIn('<pron sym="sh aa r"/>', xml)
        self.assertIn('<silence msec="140"/>', xml)
        # SAPI XML 自动降级纯文本应剥离标签并保留可读发音
        fb_auto = _sapi_xml_to_fallback_text(xml)
        self.assertTrue(fb_auto)
        self.assertNotIn("<", fb_auto)
        self.assertIn("hoykiym", fb_auto)

        # 含喉塞音 ' 的词应插入短停顿气口；多行与虚词/句尾应带韵律标签
        glottal_xml = saloye_to_sapi_xml("Ngech'ur")
        self.assertIn('<silence msec="40"/>', glottal_xml)
        prosody_xml = saloye_to_sapi_xml("Baliq Hoikim, Bum zi Hatar.\nTagh Qar Tarik kar.")
        self.assertIn('<rate absspeed="+1"><volume level="82">', prosody_xml)
        self.assertIn('<pitch absmiddle="-2">', prosody_xml)
        self.assertIn('<silence msec="460"/>', prosody_xml)

        # 丝路神经语音正字法适配（乌兹别克 / 土耳其）
        from core.saloye import saloye_to_neural_text

        uz = saloye_to_neural_text("Aminoac, Tagh Yibash eh Ngazh'ij.", voice="uz-UZ-SardorNeural")
        self.assertIn("Aminoash", uz)
        self.assertIn("Tagʻ", uz)
        self.assertIn("Ngajʼich", uz)
        tr = saloye_to_neural_text("Shahr zi Qum eh Chay.", voice="tr-TR-AhmetNeural")
        self.assertIn("Şahr", tr)
        self.assertIn("Kum", tr)
        self.assertIn("Çay", tr)

        respell = saloye_to_speech_text("Hoikim Bagh Kol")
        self.assertTrue(respell)
        self.assertNotIn("[", respell)

        self.assertTrue(_is_english_voice(SimpleNamespace(name="Microsoft Zira Desktop - English", languages=[])))
        self.assertTrue(_is_us_english_voice(SimpleNamespace(name="Microsoft Zira Desktop - English (United States)", languages=[])))
        self.assertFalse(_is_us_english_voice(SimpleNamespace(name="Microsoft Hazel Desktop - English (Great Britain)", languages=[])))
        self.assertFalse(_is_english_voice(SimpleNamespace(name="Microsoft Huihui Desktop - Chinese", languages=[])))

        if TTS_AVAILABLE and sys.platform == "win32":
            with tempfile.TemporaryDirectory() as td:
                out_wav = os.path.join(td, "saloye_test.wav")
                try:
                    synthesize_audio(
                        xml,
                        out_wav,
                        rate=160,
                        reverse=False,
                        prefer_english=True,
                        fallback_text=respell,
                    )
                except RuntimeError as exc:
                    if os.environ.get("CI"):
                        self.skipTest(f"无头 Windows CI 环境缺少可用 SAPI5 语音输出: {exc}")
                    raise
                self.assertTrue(os.path.exists(out_wav))
                self.assertGreater(os.path.getsize(out_wav), 1000)

    def test_aminoac_saloye_direct_bridge_and_lang_settings(self):
        from core.saloye import aminoac_to_saloye, saloye_to_aminoac

        # 阿米诺斯语 -> 撒罗耶语
        self.assertEqual(aminoac_to_saloye("Haimgim uy Ibash"), "Hoikim eh Yibash")
        self.assertEqual(aminoac_to_saloye("Gnahzij…"), "Ngazh'ij…")
        self.assertEqual(aminoac_to_saloye("Gnohzeynaf……"), "Ngozh'ey'naf...")

        # 撒罗耶语 -> 阿米诺斯语（支持三种声调）
        am_plain = saloye_to_aminoac("Hoikim eh Shuyeh", TONE_STYLES[2], custom_dict={})
        self.assertTrue(am_plain)
        am_tone = saloye_to_aminoac("Yeyezh som", TONE_STYLES[0], custom_dict={})
        self.assertIn("nās", am_tone.lower())

        # 语言对偏好持久化与旧配置迁移
        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, "lang_settings.json")
            save_settings(
                {
                    "source_lang": "zh",
                    "target_lang": "sl",
                    "tone_style": "无声调",
                },
                path=sp,
            )
            loaded = load_settings(path=sp)
            self.assertEqual(loaded["source_lang"], "zh")
            self.assertEqual(loaded["target_lang"], "sl")

            # 旧版仅存 tone_style="撒罗耶语" 自动迁移为 target_lang="sl"
            sp_old = os.path.join(td, "old_settings.json")
            save_settings({"tone_style": "撒罗耶语", "mode": "to_aminoac"}, path=sp_old)
            migrated = load_settings(path=sp_old)
            self.assertEqual(migrated["source_lang"], "zh")
            self.assertEqual(migrated["target_lang"], "sl")
            self.assertEqual(migrated["tone_style"], "无声调")


    def test_saloye_clause_order_punctuation_and_long_chunk_subsplit(self):
        # 1. 多分句/多句文本应保持句序与分句顺序，仅在分句内 OVS 倒序，并转为半角标点
        poem = "黑云压城城欲摧，甲光向日金鳞开。角声满天秋色里，塞上燕脂凝夜紫。"
        out = detect_and_translate(poem, self.saloye_style, custom_dict={})
        self.assertNotIn("，", out)
        self.assertNotIn("。", out)
        sents = [s.strip() for s in out.split(".") if s.strip()]
        self.assertEqual(len(sents), 2)
        # 第一句仍在前面，且拆出 黑云(bulut qara)、城(baliq)、开(hach)、金(daran)、日(kun)
        self.assertIn("bulut qara", sents[0])
        self.assertIn("baliq", sents[0])
        self.assertIn("hach nil daran", sents[0])
        self.assertIn("kun", sents[0])
        # 第二句仍在后面
        self.assertIn("yiz", sents[1].lower())

        # 2. 逆向还原同样保持句序与分句顺序
        rev = reverse_aminoac_to_pinyin(out, self.saloye_style, custom_dict={})
        rev_sents = [s.strip() for s in rev.split(".") if s.strip()]
        self.assertEqual(len(rev_sents), 2)
        self.assertIn("日", rev_sents[0])
        self.assertIn("紫", rev_sents[1])

        # 3. 否定词/大数双字短语细拆、暗->tarik 同音回避、b/h/y+ng 撇号分音及 Batch 1/2 构词
        from core.saloye import pinyin_to_saloye_word

        self.assertEqual(pinyin_to_saloye_word("青海")[0], "yiah'ngiq")
        self.assertEqual(pinyin_to_saloye_word("凝夜")[0], "yey'ngin")

        poem2 = "青海长云暗雪山，孤城遥望玉门关。黄沙百战穿金甲，不破楼兰终不还。"
        out2 = detect_and_translate(poem2, self.saloye_style, custom_dict={})
        self.assertIn("tarik", out2)
        self.assertIn("darya kok", out2)
        self.assertIn("baliq tanha", out2)
        self.assertIn("qum sarigh", out2)
        self.assertIn("Zirih daran", out2)
        self.assertIn("ven", out2)
        self.assertIn("jang bak", out2)
        self.assertIn("na", out2)
        self.assertNotIn("vubngozh", out2)
        self.assertNotIn("vop'ub", out2)

    def test_saloye_json_dynamic_loading(self):
        import json as _json
        from core.saloye import SALOYE_LEXICON, get_saloye_dict_path, load_saloye_lexicon

        dict_path = get_saloye_dict_path()
        self.assertTrue(os.path.exists(dict_path))
        self.assertGreaterEqual(len(SALOYE_LEXICON), 350)
        self.assertEqual(SALOYE_LEXICON["阿米诺斯"], ("Aminoac", "sl_loan", "[a.mi.ˈno.aʃ]"))

        # 同时兼容结构化词条（含省略 ipa 自动生成）与简写词条
        with tempfile.TemporaryDirectory() as td:
            sample_path = os.path.join(td, "custom_saloye.json")
            with open(sample_path, "w", encoding="utf-8") as f:
                _json.dump(
                    {
                        "海境": {"sl": "Hoikim", "source": "sl_loan", "ipa": "[hoj.ˈkim]"},
                        "自拟词": {"sl": "Ngech'ur", "source": "sl_mc"},
                        "简写词": "Maun'ngezh",
                    },
                    f,
                    ensure_ascii=False,
                )
            loaded = load_saloye_lexicon(sample_path)
            self.assertEqual(loaded["海境"], ("Hoikim", "sl_loan", "[hoj.ˈkim]"))
            self.assertEqual(loaded["自拟词"][0], "Ngech'ur")
            self.assertEqual(loaded["自拟词"][1], "sl_mc")
            self.assertTrue(loaded["自拟词"][2].startswith("["))
            self.assertEqual(loaded["简写词"], ("Maun'ngezh", "sl_lex", "[mawnʔ.ˈŋedʒ]"))


    def test_saloye_pos_and_derivation_helpers(self):
        import json as _json
        from core.saloye import (
            SALOYE_POS_LABELS,
            SALOYE_POS_LOOKUP,
            derive_saloye_form,
            get_saloye_dict_path,
            get_saloye_pos,
        )

        with open(get_saloye_dict_path(), "r", encoding="utf-8") as f:
            raw = _json.load(f)
        self.assertEqual(len(SALOYE_POS_LOOKUP), len(raw))
        for k, entry in raw.items():
            self.assertIn(entry.get("pos"), SALOYE_POS_LABELS, k)

        self.assertEqual(get_saloye_pos("海境"), "prop")
        self.assertEqual(get_saloye_pos("暗"), "adj")
        self.assertEqual(get_saloye_pos("破"), "v")
        self.assertEqual(get_saloye_pos("他"), "pron")
        self.assertEqual(get_saloye_pos("上"), "part")
        self.assertEqual(get_saloye_pos("三"), "num")

        self.assertEqual(derive_saloye_form("Baliq", "plural"), "Baliqlar")
        self.assertEqual(derive_saloye_form("Jang", "agent"), "Jangpa")
        self.assertEqual(derive_saloye_form("Tarik", "abstract"), "Tariki")
        self.assertEqual(derive_saloye_form("Tanha", "abstract"), "Tanhayi")
        self.assertEqual(derive_saloye_form("Qar", "adj"), "Qarig")
        self.assertEqual(derive_saloye_form("Saloye", "adj"), "Saloyig")
        self.assertEqual(derive_saloye_form("Kitab", "place"), "Kitab'xan")
        self.assertEqual(derive_saloye_form("Tarik", "causative"), "Tarik kar")
        self.assertEqual(derive_saloye_form("Tinch", "adverb"), "Tinch la")

    def test_saloye_pos_aware_syntax_and_dict_crud(self):
        from core.community_dict import load_aminoac_core_dict, save_aminoac_core_dict
        from core.saloye import delete_saloye_lexicon_entry, load_saloye_lexicon, save_saloye_lexicon_entry

        # 1. POS 轻句法：在/于+NP+方位后置词、Adj+地+V、V+了/已+V+了、N+们(-lar)、使+Adj(kar)、NP+方位
        self.assertEqual(
            detect_and_translate("在山上喝茶", self.saloye_style, custom_dict={}),
            "Chay yich tagh steng yiaz",
        )
        self.assertEqual(
            detect_and_translate("在古城里读书", self.saloye_style, custom_dict={}),
            "Kitab voqu baliq nang yiaz",
        )
        self.assertEqual(
            detect_and_translate("静静地看", self.saloye_style, custom_dict={}),
            "Tinch la kor",
        )
        self.assertEqual(
            detect_and_translate("孤独地走", self.saloye_style, custom_dict={}),
            "Tanha la yori",
        )
        self.assertEqual(
            detect_and_translate("他已经去了", self.saloye_style, custom_dict={}),
            "Dro zin vo",
        )
        self.assertEqual(
            detect_and_translate("游客们来了", self.saloye_style, custom_dict={}),
            "Kel zin qonuqlar",
        )
        self.assertEqual(
            detect_and_translate("学者们在书院里读书", self.saloye_style, custom_dict={}),
            "Kitab voqu madrasa nang yiaz bilgalar",
        )
        self.assertEqual(
            detect_and_translate("使昏暗", self.saloye_style, custom_dict={}),
            "Tarik kar",
        )
        self.assertEqual(
            detect_and_translate("塞上", self.saloye_style, custom_dict={}),
            "Qala steng",
        )
        # 英文句号保持句末，且纯拉丁/撒语粘贴到中->撒时不倒乱词序和标点
        self.assertEqual(
            detect_and_translate("Dipi Aglix, Shah Saloyig.", self.saloye_style, custom_dict={}),
            "Dipi Aglix, Shah Saloyig.",
        )
        self.assertEqual(
            detect_and_translate("海境与术伊.", self.saloye_style, custom_dict={}),
            "Shuyeh eh Hoikim.",
        )
        self.assertEqual(
            detect_and_translate("去圣索菲亚.", self.saloye_style, custom_dict={}),
            "St. Sophia dro.",
        )
        # 时间冒号 08:30–21:00 不应被拆作分句标点，温度/数字区间/编号/扩展名不应被倒序或误大写
        time_out = detect_and_translate("08:30–21:00 开放", self.saloye_style, custom_dict={})
        self.assertIn("08:30", time_out)
        self.assertIn("21:00", time_out)
        self.assertIn("14–22°C", detect_and_translate("晴朗（14–22°C）", self.saloye_style, custom_dict={}))
        self.assertIn("EXV-T01", detect_and_translate("EXV-T01 模型", self.saloye_style, custom_dict={}))
        self.assertIn("2–3", detect_and_translate("2–3 小时", self.saloye_style, custom_dict={}))
        self.assertIn(".txt", detect_and_translate("导出 .txt 档案", self.saloye_style, custom_dict={}))
        # 非字面复合词不应误拆为字面词根（周边!=hafta kanar、中心!=sning ngozh、青年!=sard kok、非遗!=na）
        self.assertNotIn("hafta", detect_and_translate("周边书铺", self.saloye_style, custom_dict={}))
        self.assertNotIn("sning", detect_and_translate("中心广场", self.saloye_style, custom_dict={}))
        self.assertNotIn("sard kok", detect_and_translate("青年艺术", self.saloye_style, custom_dict={}))
        self.assertNotIn("na", detect_and_translate("非遗木偶", self.saloye_style, custom_dict={}).split())
        # 撒罗耶语 -> 中文：派生词识别（-ig / -lar / -pa）与 SOV/OVS 句法还原
        self.assertEqual(
            reverse_aminoac_to_pinyin("Dipi Aglix, Shah Saloyig.", self.saloye_style, custom_dict={}),
            "阿格里希典志, 撒罗耶的王.",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Hagar Jangpa Kel Xah, De Hargiz Na Buz.", self.saloye_style, custom_dict={}),
            "若 战士 将来, 它 终不破.",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Tash Steng Dipi Biti, Sard Hazar Dran Xah.", self.saloye_style, custom_dict={}),
            "石上 写 典志, 将思 千年.",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Kitab Voqu Madrasa Nang yiaz Bilgalar", self.saloye_style, custom_dict={}),
            "学者们 在书院里 读书",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Nerlar Aminoac, Hatar ngoc Kel Zin.", self.saloye_style, custom_dict={}),
            "阿米诺斯人们, 从火 已来.",
        )

        # 2. 逐词对照携带 pos 与 pos_label
        rows = translate_breakdown("暗山", self.saloye_style, custom_dict={})
        self.assertTrue(rows)
        rows_single = translate_breakdown("暗与破", self.saloye_style, custom_dict={})
        by_w = {r["word"]: r for r in rows_single}
        self.assertEqual(by_w["暗"]["pos"], "adj")
        self.assertEqual(by_w["暗"]["pos_label"], "形容词")
        self.assertEqual(by_w["破"]["pos"], "v")
        self.assertEqual(by_w["破"]["pos_label"], "动词")

        # 3. 撒语/阿语本地核心 JSON 词典读写增删
        with tempfile.TemporaryDirectory() as td:
            sl_tmp = os.path.join(td, "saloye_tmp.json")
            entry = save_saloye_lexicon_entry("新测试", "Yangi", source="sl_ot", pos="adj", file_path=sl_tmp)
            self.assertEqual(entry["sl"], "Yangi")
            self.assertEqual(entry["pos"], "adj")
            self.assertIn("新测试", load_saloye_lexicon(sl_tmp))
            self.assertTrue(delete_saloye_lexicon_entry("新测试", file_path=sl_tmp))
            self.assertNotIn("新测试", load_saloye_lexicon(sl_tmp))

            am_tmp = os.path.join(td, "aminoac_tmp.json")
            saved_am = save_aminoac_core_dict({"测试": "Ihssec"}, file_path=am_tmp)
            self.assertEqual(saved_am, {"测试": "Ihssec"})
            self.assertEqual(load_aminoac_core_dict(am_tmp), {"测试": "Ihssec"})

    def test_aminoac_reverse_core_dict_keep_ascii_and_unicode(self):
        import unicodedata

        # 1. 默认加载 dicts/aminoac.json 并支持多词与含标点专名匹配，优先规范短名
        self.assertEqual(reverse_aminoac_to_pinyin("Gnehcug Hoikim", TONE_STYLES[2]), "霍伊肯古城")
        self.assertEqual(
            reverse_aminoac_to_pinyin("Ougehgnog Gnabnail Aminoac", TONE_STYLES[2]),
            "阿米诺斯联邦共和国",
        )
        self.assertEqual(reverse_aminoac_to_pinyin("Al'amic", TONE_STYLES[2]), "阿拉米斯")
        self.assertEqual(reverse_aminoac_to_pinyin("A-Lone I", TONE_STYLES[2]), "阿龙一世")
        self.assertEqual(reverse_aminoac_to_pinyin("St. Sophia.", TONE_STYLES[2]), "圣索菲亚.")
        self.assertEqual(reverse_aminoac_to_pinyin("Haimgim uy Ibash", TONE_STYLES[2]), "伊巴什与海境")
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                "Haimgim uy Ibash", TONE_STYLES[2], options={"pinyin_to_hanzi": False}
            ),
            "伊巴什 yu 海境",
        )

        # 2. keep_ascii=True 不再跳过合法阿米诺斯语倒写词，同时保护英文/数字/编号
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                "Eijihs oahin",
                TONE_STYLES[2],
                custom_dict={},
                options={"keep_ascii": True, "pinyin_to_hanzi": False},
            ),
            "nihao shijie",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                "2026 Python oahin",
                TONE_STYLES[2],
                custom_dict={},
                options={"keep_ascii": True, "pinyin_to_hanzi": False},
            ),
            "nihao Python 2026",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                "2026 Python oahin",
                TONE_STYLES[2],
                custom_dict={},
                options={"keep_ascii": True},
            ),
            "你好 Python 2026",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                "4eij4ihs o3ah3in",
                TONE_STYLES[1],
                custom_dict={},
                options={"keep_ascii": True, "pinyin_to_hanzi": False},
            ),
            "ni3ha3o shi4jie4",
        )

        # 3. 英文句号断句与 NFD 组合音标安全反转
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                "Eijihs. Oahin.",
                TONE_STYLES[2],
                custom_dict={},
                options={"pinyin_to_hanzi": False},
            ),
            "nihao. shijie.",
        )
        nfd_text = unicodedata.normalize("NFD", "Èijìhs oǎhǐn")
        self.assertEqual(
            reverse_aminoac_to_pinyin(
                nfd_text,
                TONE_STYLES[0],
                custom_dict={},
                options={"pinyin_to_hanzi": False},
            ),
            "nǐhǎo shìjiè",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin(nfd_text, TONE_STYLES[0], custom_dict={}),
            "你好世界",
        )

        # 4. 正向含标点句中保留自定义多字含间隔号人名
        from core.community_dict import load_aminoac_core_dict

        am_core = load_aminoac_core_dict()
        self.assertIn(
            "Boan Ibashwig",
            detect_and_translate("堡安·伊巴什维格，你好。", TONE_STYLES[2], custom_dict=am_core),
        )

    def test_saloye_exact_syllable_inverse_and_syntax_upgrades(self):
        from core.saloye import pinyin_to_saloye_word, reverse_saloye_token

        # 1. 精确 414 合法拼音音节 DP 逆向还原（修复 voa/vou/voy/yu+/v->w/oal 失真）
        for zh_word in ("花椒", "电脑", "温暖", "旅游", "朋友", "文化", "社会", "中国", "网络", "老师", "问题", "思考", "工作", "来到", "古老"):
            sl_w, expected_py = pinyin_to_saloye_word(zh_word)
            self.assertEqual(
                reverse_saloye_token(sl_w, inverse_custom={}),
                expected_py,
                f"{zh_word} -> {sl_w}",
            )

        # 2. 数字、原子词块、全大写缩写与未收录外源专名原样保留
        self.assertEqual(
            reverse_aminoac_to_pinyin("Bitig voyman Hurs 48", self.saloye_style, custom_dict={}),
            "48小时 漫游 手记",
        )
        self.assertEqual(reverse_saloye_token("Kroran", inverse_custom={}), "Kroran")
        self.assertEqual(reverse_saloye_token("ATLAS", inverse_custom={}), "ATLAS")
        self.assertEqual(
            reverse_aminoac_to_pinyin("08:30–21:00 hach", self.saloye_style, custom_dict={}),
            "08:30–21:00 开",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("EXV-T01 kor", self.saloye_style, custom_dict={}),
            "看 EXV-T01",
        )

        # 3. 迭代 NP / 三词复合 / 嵌套属格 / 通用短词根与动词及物性还原
        self.assertEqual(
            reverse_aminoac_to_pinyin("Tagh Qar Tarik kar", self.saloye_style, custom_dict={}),
            "使暗 雪山",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Zong Duvar Qash Ven", self.saloye_style, custom_dict={}),
            "望 玉门关",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Baliq Tanha ngoc Men", self.saloye_style, custom_dict={}),
            "我 从孤城",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Qum Sarigh yiaz Jang Bak", self.saloye_style, custom_dict={}),
            "在黄沙 百战",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Kroran Na Buz Zin Da", self.saloye_style, custom_dict={}),
            "已不破 Kroran 则",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Yeyezh som niy'ad", self.saloye_style, custom_dict={}),
            "打印 三折页",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("St. Sophia dro.", self.saloye_style, custom_dict={}),
            "去 圣索菲亚.",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Tamgha zi Tagh Qar", self.saloye_style, custom_dict={}),
            "雪山之印",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Bitig zi Baliq Hoikim", self.saloye_style, custom_dict={}),
            "霍伊肯古城之手记",
        )

        # 4. bar 跨词性消歧（有[v] vs 全部[num]）
        self.assertEqual(
            reverse_aminoac_to_pinyin("Men Kitab Bar", self.saloye_style, custom_dict={}),
            "我 有 书",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Kitab Bar Men", self.saloye_style, custom_dict={}),
            "我 有 书",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Baliq yiaz Suv Bar", self.saloye_style, custom_dict={}),
            "在城 有 水",
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin("Kishi Bar Kel Zin", self.saloye_style, custom_dict={}),
            "全部民 已来",
        )

        # 5. 未收录中文动词 + 了 自动走 V zin，避免“了”误转 yel 撞词典“风”
        sl_cover = detect_and_translate("白雪覆盖了古老的城墙。", self.saloye_style, custom_dict={})
        self.assertIn("zin", sl_cover)
        self.assertNotIn("yel", sl_cover.split())
        back_cover_py = reverse_aminoac_to_pinyin(
            sl_cover, self.saloye_style, custom_dict={}, options={"pinyin_to_hanzi": False}
        )
        self.assertIn("已fugai", back_cover_py)
        self.assertNotIn("风", back_cover_py)
        back_cover_zh = reverse_aminoac_to_pinyin(sl_cover, self.saloye_style, custom_dict={})
        self.assertEqual(back_cover_zh, "白雪 已覆盖 古老 之 城墙.")

    def test_offline_p2c_decoder_aminoac_and_saloye(self):
        from core.p2c import pinyin_to_hanzi, pinyin_to_hanzi_candidates

        # 1. 带声调消歧（音节切分歧义 + 同音字歧义）
        self.assertEqual(pinyin_to_hanzi("huājiāo"), "花椒")
        self.assertEqual(pinyin_to_hanzi("huājiào"), "花轿")
        self.assertEqual(pinyin_to_hanzi("xīān"), "西安")
        self.assertEqual(pinyin_to_hanzi("fāngàn"), "方案")
        self.assertEqual(pinyin_to_hanzi("fǎngǎn"), "反感")
        self.assertEqual(pinyin_to_hanzi("ni3ha3o"), "你好")
        cands = [w for w, _, _ in pinyin_to_hanzi_candidates("shijie", top_k=5)]
        self.assertIn("世界", cands)

        # 2. 阿米诺斯语三声调整句闭环还原为自然汉字
        samples = [
            "今天天气不错，我们走吧！",
            "人工智能正在改变世界。",
            "这是一个非常重要的方案。",
            "白雪覆盖了古老的城墙。",
            "他在图书馆安静地看书。",
            "我们需要提高翻译准确率。",
            "请把这份文件发给我。",
        ]
        for style in TONE_STYLES[:3]:
            for sent in samples:
                am = detect_and_translate(sent, style, custom_dict={})
                back = reverse_aminoac_to_pinyin(am, style)
                self.assertEqual(back, sent, f"{style.name}: {sent} -> {am} -> {back}")

        # 古韵/音韵下连“花椒和白菜放在木桌上。”也能精确区分“花椒”与“木桌”
        for style in (TONE_STYLES[0], TONE_STYLES[1]):
            am_food = detect_and_translate("花椒和白菜放在木桌上。", style, custom_dict={})
            self.assertEqual(reverse_aminoac_to_pinyin(am_food, style), "花椒和白菜放在木桌上。")

        # 3. 撒罗耶语词典锚点约束 Viterbi 解码（解决 jin+天/天+qi/不+cuo、已+覆盖、楼兰、方案 等）
        sl_weather = detect_and_translate("今天天气不错，我们去湖神庙喝蜜茶。", self.saloye_style, custom_dict={})
        self.assertEqual(
            reverse_aminoac_to_pinyin(sl_weather, self.saloye_style, custom_dict={}),
            "今 天 天 气 不 错, 我们 去 湖神庙 喝 蜜茶.",
        )
        sl_poem = detect_and_translate(
            "青海长云暗雪山，孤城遥望玉门关。黄沙百战穿金甲，不破楼兰终不还。",
            self.saloye_style,
            custom_dict={},
        )
        self.assertEqual(
            reverse_aminoac_to_pinyin(sl_poem, self.saloye_style, custom_dict={}),
            "青海 长云 暗雪山, 孤城 望 玉门关. 黄沙 百战 穿 金甲, 不 破 楼兰 终 不 归.",
        )
        sl_happy = detect_and_translate("我很高兴来到海境。", self.saloye_style, custom_dict={})
        self.assertEqual(
            reverse_aminoac_to_pinyin(sl_happy, self.saloye_style, custom_dict={}),
            "我 很 高兴 来到 海境.",
        )
        sl_acc = detect_and_translate("我们需要提高翻译准确率。", self.saloye_style, custom_dict={})
        self.assertEqual(
            reverse_aminoac_to_pinyin(sl_acc, self.saloye_style, custom_dict={}),
            "我们 需要 提高 翻译 准确率.",
        )

        # 4. pinyin_to_hanzi 规则开关持久化
        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, "p2c_settings.json")
            save_settings({"options": {"pinyin_to_hanzi": False}}, path=sp)
            loaded = load_settings(path=sp)
            self.assertFalse(loaded["options"]["pinyin_to_hanzi"])

    def test_reverse_breakdown_and_candidate_reassembly(self):
        from core.translate import reassemble_reverse_breakdown, reverse_breakdown

        # 1. 撒罗耶语逆向逐词对照与多候选切换（含 OOV 拼音候选与词典多义项）
        sl_rows = reverse_breakdown(
            "Ngash'ouzh dar yiaz'ngaf yiac'iab eh voaj'auh.",
            self.saloye_style,
            custom_dict={},
            top_k=5,
        )
        by_sl = {r["word"].lower(): r for r in sl_rows}
        self.assertEqual(by_sl["voaj'auh"]["source"], "p2c")
        self.assertIn("花椒", by_sl["voaj'auh"]["candidates"])
        self.assertIn("木材", by_sl["dar"]["candidates"])
        self.assertIn("和", by_sl["eh"]["candidates"])
        # 模拟用户在弹窗点击“花椒”备选并重新拼接译文
        by_sl["voaj'auh"]["result"] = "花椒"
        self.assertEqual(
            reassemble_reverse_breakdown(sl_rows, self.saloye_style),
            "花椒 与 白菜 放在 木 桌上.",
        )

        # 撒语派生词与多义词典候选
        derived_rows = reverse_breakdown("Qonuqlar Baliq Bar", self.saloye_style, custom_dict={})
        by_d = {r["word"].lower(): r for r in derived_rows}
        self.assertEqual(by_d["qonuqlar"]["source"], "sl_derived")
        self.assertIn("游客们", by_d["qonuqlar"]["candidates"])
        self.assertIn("古城", by_d["baliq"]["candidates"])
        self.assertIn("全部", by_d["bar"]["candidates"])

        # 2. 阿米诺斯语逆向逐词对照（含内置核心词典多候选与离线转汉字候选）
        am_rows = reverse_breakdown("Haimgim uy Ibash", TONE_STYLES[2])
        by_am = {r["word"]: r for r in am_rows}
        self.assertEqual(by_am["Haimgim"]["source"], "am_core")
        self.assertIn("海境市", by_am["Haimgim"]["candidates"])
        self.assertEqual(by_am["uy"]["source"], "p2c")
        self.assertEqual(reassemble_reverse_breakdown(am_rows, TONE_STYLES[2]), "伊巴什与海境")
        by_am["Haimgim"]["result"] = "海境市"
        self.assertEqual(reassemble_reverse_breakdown(am_rows, TONE_STYLES[2]), "伊巴什与海境市")

        md = format_breakdown(am_rows, fmt="md")
        self.assertIn("阿语词典", md)
        self.assertIn("离线转汉字", md)

    def test_ai_postedit_grounding_mocked_http_and_settings(self):
        import io
        import json as _json
        from unittest.mock import patch

        from core.ai_postedit import (
            _clean_llm_output,
            build_postedit_messages,
            normalize_ai_config,
            postedit_translation,
        )

        # 1. 词典锚点与备选词正确注入提示词
        msgs = build_postedit_messages(
            "Ngash'ouzh dar yiaz'ngaf yiac'iab eh voaj'auh.",
            "花轿 与 白菜 放在 木 桌上.",
            tone_style=self.saloye_style,
            custom_dict={},
        )
        self.assertEqual(len(msgs), 2)
        self.assertIn("词典锚点", msgs[0]["content"])
        self.assertIn("花椒", msgs[1]["content"])
        self.assertIn("备选:", msgs[1]["content"])

        # 2. 清理思考标签、代码块与引号
        self.assertEqual(
            _clean_llm_output("<think>分析中...</think>\n```text\n“花椒与白菜放在木桌上。”\n```"),
            "花椒与白菜放在木桌上。",
        )

        # 3. 模拟 OpenAI 兼容接口调用验证请求载荷、Header 与返回结果
        captured = {}

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["body"] = _json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            resp_json = {
                "choices": [{"message": {"content": "花椒和白菜放在木桌上。"}}]
            }
            return _FakeResp(_json.dumps(resp_json, ensure_ascii=False).encode("utf-8"))

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            polished = postedit_translation(
                "Ngash'ouzh dar yiaz'ngaf yiac'iab eh voaj'auh.",
                draft_zh="花轿 与 白菜 放在 木 桌上.",
                tone_style=self.saloye_style,
                ai_config={
                    "enabled": True,
                    "base_url": "http://localhost:11434/v1",
                    "api_key": "test-key",
                    "model": "qwen2.5:3b",
                    "timeout": 20,
                },
                custom_dict={},
            )
        self.assertEqual(polished, "花椒和白菜放在木桌上。")
        self.assertEqual(captured["url"], "http://localhost:11434/v1/chat/completions")
        self.assertEqual(captured["auth"], "Bearer test-key")
        self.assertEqual(captured["body"]["model"], "qwen2.5:3b")
        self.assertEqual(captured["timeout"], 20)

        # 4. 参数校验与 settings.json 持久化
        with self.assertRaises(ValueError):
            postedit_translation(
                "Hoikim",
                tone_style=self.saloye_style,
                ai_config={"base_url": "ftp://bad", "model": "m"},
            )
        norm = normalize_ai_config({"enabled": True, "timeout": 999, "preset": "deepseek"})
        self.assertEqual(norm["timeout"], 120)
        self.assertEqual(norm["preset"], "deepseek")

        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, "ai_settings.json")
            save_settings(
                {
                    "ai_config": {
                        "enabled": True,
                        "preset": "deepseek",
                        "base_url": "https://api.deepseek.com/v1",
                        "model": "deepseek-chat",
                        "timeout": 30,
                    }
                },
                path=sp,
            )
            loaded = load_settings(path=sp)
            self.assertTrue(loaded["ai_config"]["enabled"])
            self.assertEqual(loaded["ai_config"]["model"], "deepseek-chat")
            self.assertEqual(loaded["ai_config"]["timeout"], 30)


if __name__ == "__main__":
    unittest.main()
