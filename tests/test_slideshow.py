"""image-slideshow.pyw のテスト。 実行: python -m unittest discover -s tests -v

画面(Tk)は実際に作るが表示はせず、確認ダイアログとゴミ箱は差し替える。
画像は一時フォルダに作るので、実際の写真や設定ファイルには触れない。
"""
import importlib.util
import json
import os
import tempfile
import tkinter as tk
import unittest
from importlib.machinery import SourceFileLoader
from unittest import mock

from PIL import Image

_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "image-slideshow.pyw")
_loader = SourceFileLoader("image_slideshow", _SRC)
ss = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(ss)


class AppTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.settings_file = os.path.join(self.dir, "conf", "settings.json")
        self.patch(ss, "settings_path", lambda: self.settings_file)
        self.patch(ss, "send2trash", os.remove)
        self.showerror = self.patch(ss.messagebox, "showerror", mock.Mock())
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.app = ss.App(self.root)
        self.app.sort_var.set("ファイル名順")

    def patch(self, target, name, new):
        p = mock.patch.object(target, name, new)
        p.start()
        self.addCleanup(p.stop)
        return new

    def make(self, *names):
        paths = []
        for n in names:
            p = os.path.join(self.dir, n)
            Image.new("RGB", (4, 4), "red").save(p)
            paths.append(p)
        return paths

    def load(self, *names):
        paths = self.make(*names)
        self.app._add_paths(paths)
        return paths

    def names(self):
        return [os.path.basename(p) for p in self.app.files]

    def current(self):
        return os.path.basename(self.app.current_path())

    def advance_while_asking(self, answer):
        """ダイアログを開いている間に自動送りが1枚進んだ状況を作る"""
        def ask(*_a, **_k):
            self.app.next()
            return answer
        return ask


class DeleteTest(AppTestCase):
    def test_delete_moves_to_next(self):
        a, b, c = self.load("a.png", "b.png", "c.png")
        self.patch(ss.messagebox, "askyesno", lambda *x, **k: True)
        self.app.delete_current()
        self.assertEqual(self.names(), ["b.png", "c.png"])
        self.assertEqual(self.current(), "b.png")
        self.assertFalse(os.path.exists(a))

    def test_auto_advance_during_confirm_removes_confirmed_file(self):
        a, b, c = self.load("a.png", "b.png", "c.png")
        self.patch(ss.messagebox, "askyesno", self.advance_while_asking(True))
        self.app.delete_current()
        self.assertEqual(self.names(), ["b.png", "c.png"])
        self.assertEqual(self.current(), "b.png")
        self.assertTrue(os.path.exists(b))

    def test_delete_last_wraps_to_first(self):
        self.load("a.png", "b.png")
        self.app.prev()
        self.patch(ss.messagebox, "askyesno", lambda *x, **k: True)
        self.app.delete_current()
        self.assertEqual(self.current(), "a.png")

    def test_cancel_keeps_file(self):
        a, = self.load("a.png")
        self.patch(ss.messagebox, "askyesno", lambda *x, **k: False)
        self.app.delete_current()
        self.assertEqual(self.names(), ["a.png"])
        self.assertTrue(os.path.exists(a))


class RenameTest(AppTestCase):
    def ask(self, func):
        self.patch(ss.simpledialog, "askstring", func)
        self.app.rename_current()

    def test_auto_advance_during_input_renames_original_target(self):
        self.load("a.png", "b.png", "c.png")
        self.ask(self.advance_while_asking("z"))
        self.assertEqual(self.names(), ["z.png", "b.png", "c.png"])
        self.assertEqual(sorted(n for n in os.listdir(self.dir) if n.endswith(".png")),
                         ["b.png", "c.png", "z.png"])

    def test_case_only_rename(self):
        self.load("photo.png")
        self.ask(lambda *x, **k: "Photo")
        self.showerror.assert_not_called()
        self.assertIn("Photo.png", os.listdir(self.dir))
        self.assertEqual(self.names(), ["Photo.png"])

    def test_existing_name_is_refused(self):
        self.load("a.png", "b.png")
        self.ask(lambda *x, **k: "b")
        self.showerror.assert_called_once()
        self.assertEqual(self.names(), ["a.png", "b.png"])

    def test_invalid_name_is_refused(self):
        self.load("a.png")
        self.ask(lambda *x, **k: "../x")
        self.showerror.assert_called_once()
        self.assertEqual(self.names(), ["a.png"])


class SettingsTest(AppTestCase):
    def test_save_and_load(self):
        self.app.interval.set("10")
        self.app.save_settings()
        self.assertEqual(ss.load_settings()["interval"], "10")

    def test_failed_write_keeps_previous_settings(self):
        self.app.interval.set("10")
        self.app.save_settings()
        self.app.interval.set("30")
        with mock.patch.object(ss.json, "dump", side_effect=OSError):
            self.app.save_settings()
        self.assertEqual(ss.load_settings()["interval"], "10")

    def test_broken_file_is_ignored(self):
        os.makedirs(os.path.dirname(self.settings_file))
        for text in ("{", json.dumps([1, 2])):
            with open(self.settings_file, "w", encoding="utf-8") as f:
                f.write(text)
            self.assertEqual(ss.load_settings(), {})


class ListTest(AppTestCase):
    def test_natural_order_and_no_duplicates(self):
        paths = self.load("10.png", "2.png", "1.png")
        self.assertEqual(self.names(), ["1.png", "2.png", "10.png"])
        self.assertEqual(self.app._add_paths(paths + ["memo.txt"]), 0)


class AddTest(AppTestCase):
    def add_folder(self, path):
        self.patch(ss.filedialog, "askdirectory", lambda *x, **k: path)
        self.app.add_folder()

    def add_files(self, paths):
        self.patch(ss.filedialog, "askopenfilenames", lambda *x, **k: paths)
        self.app.add_files()

    def test_first_folder_shows_first_and_starts_auto(self):
        self.make("b.png", "a.png")
        self.add_folder(self.dir)
        self.assertEqual(self.current(), "a.png")
        self.assertIsNotNone(self.app.auto_job)

    def test_first_files_show_first_and_start_auto(self):
        self.add_files(self.make("b.png", "a.png"))
        self.assertEqual(self.current(), "a.png")
        self.assertIsNotNone(self.app.auto_job)

    def test_later_add_keeps_current_and_stays_stopped(self):
        self.add_files(self.make("b.png", "c.png"))
        self.app.toggle_auto()
        self.app.next()
        self.add_files(self.make("a.png"))
        self.assertEqual(self.current(), "c.png")
        self.assertIsNone(self.app.auto_job)

    def test_cancelled_dialog_does_nothing(self):
        self.add_folder("")
        self.add_files("")
        self.assertEqual(self.names(), [])
        self.assertIsNone(self.app.auto_job)


class AutoTest(AppTestCase):
    def test_tick_advances_and_reschedules(self):
        self.load("a.png", "b.png")
        self.app.toggle_auto()
        first = self.app.auto_job
        self.root.after_cancel(first)
        self.app._auto_tick()
        self.assertEqual(self.current(), "b.png")
        self.assertNotIn(self.app.auto_job, (None, first))
        self.assertEqual(self.app.auto_btn.cget("text"), "■ 停止")

    def test_stop_cancels_timer(self):
        self.load("a.png")
        self.app.toggle_auto()
        job = self.app.auto_job
        self.app.toggle_auto()
        self.assertIsNone(self.app.auto_job)
        self.assertNotIn(job, self.root.tk.call("after", "info"))
        self.assertEqual(self.app.auto_btn.cget("text"), "▶ 自動送り")


class FullscreenTest(AppTestCase):
    def test_enter_and_exit(self):
        self.load("a.png")
        for rect in (None, (0, 0, 800, 600)):
            with self.subTest(rect=rect), mock.patch.object(ss, "monitor_rect", lambda _w: rect):
                self.app.enter_fullscreen()
                self.assertTrue(self.app.fullscreen)
                self.app.exit_fullscreen()
                self.assertFalse(self.app.fullscreen)
                self.assertIsNone(self.app._cursor_job)
                self.assertTrue(self.app.bar.winfo_manager())


class WindowGeometryTest(AppTestCase):
    def saved(self):
        with open(self.settings_file, encoding="utf-8") as f:
            return json.load(f)["window"]

    def show_window(self, geometry):
        self.root.deiconify()
        self.root.geometry(geometry)
        self.root.update()

    def close(self):
        with mock.patch.object(self.root, "destroy"):
            self.app.close()

    def test_close_saves_geometry(self):
        self.show_window("700x500+40+60")
        expected = self.root.geometry()
        self.close()
        self.assertEqual(self.saved(), expected)

    def test_non_normal_state_keeps_last_normal_geometry(self):
        self.show_window("700x500+40+60")
        self.app._remember_geometry()
        expected = self.app._window
        for state in ("zoomed", "iconic"):
            with self.subTest(state=state), mock.patch.object(self.root, "state", lambda: state):
                self.root.geometry("800x600+0+0")
                self.root.update_idletasks()
                self.close()
                self.assertEqual(self.saved(), expected)

    def test_fullscreen_keeps_previous_geometry(self):
        self.show_window("700x500+40+60")
        self.app._remember_geometry()
        expected = self.app._window
        self.app.fullscreen = True
        self.root.geometry("800x600+0+0")
        self.close()
        self.assertEqual(self.saved(), expected)

    def test_restore_geometry(self):
        self.assertEqual(ss.restore_geometry(self.root, "700x500+40+60"), "700x500+40+60")
        for bad in (None, 5, "", "700x500", "axb+1+1", "0x0+0+0",
                    "700x500+99999+0", "700x500+0+-5000", "999999x500+0+0"):
            with self.subTest(bad=bad):
                self.assertEqual(ss.restore_geometry(self.root, bad), ss.DEFAULT_GEOMETRY)


if __name__ == "__main__":
    unittest.main()
