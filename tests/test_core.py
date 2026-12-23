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
        # 逆向还原括号方向同样正确
        self.assertEqual(
            reverse_aminoac_to_pinyin("（oahin） ihsec。", TONE_STYLES[2], custom_dict={}),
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
        )

        packs = load_local_community_index()
        self.assertGreaterEqual(len(packs), 2)
        dicts_dir = os.path.join(PROJECT_ROOT, "dicts")
        for pack in packs:
            fname = _validate_pack_filename(pack["file"])
            fpath = os.path.join(dicts_dir, fname)
            self.assertTrue(os.path.exists(fpath), fpath)
            with open(fpath, "r", encoding="utf-8") as f:
                data = _json.load(f)
            self.assertIsInstance(data, dict)
            self.assertEqual(len(data), pack["count"])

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
        restored = reverse_aminoac_to_pinyin(aminoac, TONE_STYLES[2], custom_dict={})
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


class TestWebFallbackWithoutJieba(unittest.TestCase):
    def test_translate_and_breakdown_without_jieba(self):
        import core.translate as tr

        orig_jieba = tr.jieba
        try:
            tr.jieba = None
            custom = {"阿米诺斯": "Aminoac", "你好": "Oahin"}
            # 最长匹配词典 + 成对括号翻转 + 标点智能拼接
            out = detect_and_translate(
                "（你好）阿米诺斯！", TONE_STYLES[2], custom_dict=custom
            )
            self.assertEqual(out, "Aminoac （Oahin）！")
            rows = translate_breakdown("你好阿米诺斯！", TONE_STYLES[2], custom_dict=custom)
            self.assertEqual([(r["word"], r["source"]) for r in rows], [
                ("你好", "dict"),
                ("阿米诺斯", "dict"),
                ("！", "punct"),
            ])
            # 无词典命中时按单字/ASCII 切分，不依赖 jieba
            out_ascii = detect_and_translate(
                "世界 AI", TONE_STYLES[2], custom_dict={}, options={"keep_ascii": True}
            )
            self.assertEqual(out_ascii, "AI eij ihs")
            # save_custom_dict 在无 jieba 环境下不报错
            with tempfile.TemporaryDirectory() as td:
                dp = os.path.join(td, "custom_dict.json")
                save_custom_dict({"测试词": "Test"}, file_path=dp)
                self.assertEqual(reload_custom_dict(file_path=dp), {"测试词": "Test"})
        finally:
            tr.jieba = orig_jieba


if __name__ == "__main__":
    unittest.main()
