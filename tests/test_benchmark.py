from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark


class LvceBenchmarkTests(unittest.TestCase):
    def test_memory_optimized_lvce_uses_the_regular_lvce_launch_adapter(self):
        regular = benchmark.load_editor("lvce")
        optimized = benchmark.load_editor("lvce-memory-optimized")
        self.assertEqual(optimized["binary"], regular["binary"])
        self.assertEqual(optimized["version"], regular["version"])
        self.assertTrue(optimized["archive"].startswith("lvce-memory-optimized-"))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            commands = {}
            for editor in [regular, optimized]:
                binary = root / ".tmp/apps" / editor["id"] / editor["binary"]
                binary.parent.mkdir(parents=True)
                binary.touch()
                with mock.patch.object(benchmark, "ROOT", root):
                    commands[editor["id"]] = benchmark.command_for(editor, root / editor["id"] / "home")
        self.assertEqual(commands["lvce"][1:3], ["--disable-gpu", "--no-sandbox"])
        self.assertEqual(commands["lvce-memory-optimized"][1:4], ["--disable-gpu", "--no-sandbox", "--user-data-dir"])
        self.assertIn(str(root / "lvce-memory-optimized/home/profile"), commands["lvce-memory-optimized"])


class CursorBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.editor = benchmark.load_editor("cursor")

    def test_cursor_command_uses_an_isolated_profile_and_skips_welcome(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / ".tmp/apps/cursor/usr/share/cursor/cursor"
            binary.parent.mkdir(parents=True)
            binary.touch()
            with mock.patch.object(benchmark, "ROOT", root):
                command = benchmark.command_for(self.editor, root / "home")
        self.assertIn("--user-data-dir", command)
        self.assertIn("--skip-welcome", command)
        self.assertIn("--skip-release-notes", command)
        self.assertIn("--disable-workspace-trust", command)
        self.assertIn("--disable-extensions", command)

    def test_profile_welcome_state_is_repeat_safe(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            database = home / "profile/User/globalStorage/state.vscdb"
            database.parent.mkdir(parents=True)
            with sqlite3.connect(database) as connection:
                connection.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
                connection.execute("INSERT INTO ItemTable VALUES (?, ?)", (
                    "cursorai/donotchange/privacyMode", "false"
                ))
            benchmark.prepare_cursor_profile(self.editor, home, {}, home / "out.log", home / "err.log")
            benchmark.prepare_cursor_profile(self.editor, home, {}, home / "out.log", home / "err.log")
            with sqlite3.connect(database) as connection:
                values = dict(connection.execute("SELECT key, value FROM ItemTable"))
            self.assertEqual(values, benchmark.CURSOR_WELCOME_VALUES)

    def test_vscode_profile_disables_cursor_blinking_and_preserves_settings(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            settings = home / "profile/User/settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text('{"workbench.colorTheme": "Default Dark+"}\n')

            benchmark.prepare_vscode_profile(home)

            self.assertEqual(benchmark.json.loads(settings.read_text()), {
                "workbench.colorTheme": "Default Dark+",
                "editor.cursorBlinking": "solid",
            })

    def test_vscode_trial_sets_isolated_profile_before_launch(self):
        editor = benchmark.load_editor("vscode")
        process = mock.Mock(pid=123, returncode=None)
        process.poll.return_value = None
        measurement = {"valid": True, "cpuUsec": 0}

        def launch(command, **_kwargs):
            profile_index = command.index("--user-data-dir") + 1
            settings = Path(command[profile_index]) / "User/settings.json"
            self.assertEqual(benchmark.json.loads(settings.read_text()), benchmark.VSCODE_SETTINGS)
            return process

        with mock.patch.object(benchmark.subprocess, "Popen", side_effect=launch), \
                mock.patch.object(benchmark, "command_for", side_effect=lambda _editor, home: [
                    "code", "--user-data-dir", str(home / "profile")
                ]), \
                mock.patch.object(benchmark, "wait_for_vscode_workbench"), \
                mock.patch.object(benchmark, "cgroup_measurement", return_value=None), \
                mock.patch.object(benchmark, "process_measurement", return_value=measurement), \
                mock.patch.object(benchmark, "terminate_process_group"):
            result = benchmark.trial(editor, settle_seconds=0, sample_seconds=1)

        self.assertTrue(result["valid"])

    def test_other_editor_trial_does_not_create_vscode_settings(self):
        editor = benchmark.load_editor("basic-electron")
        process = mock.Mock(pid=123, returncode=None)
        process.poll.return_value = None
        measurement = {"valid": True, "cpuUsec": 0}

        def launch(_command, **kwargs):
            self.assertFalse((Path(kwargs["cwd"]) / "profile/User/settings.json").exists())
            return process

        with mock.patch.object(benchmark.subprocess, "Popen", side_effect=launch), \
                mock.patch.object(benchmark, "command_for", return_value=["editor"]), \
                mock.patch.object(benchmark, "cgroup_measurement", return_value=None), \
                mock.patch.object(benchmark, "process_measurement", return_value=measurement), \
                mock.patch.object(benchmark, "terminate_process_group"):
            result = benchmark.trial(editor, settle_seconds=0, sample_seconds=1)

        self.assertTrue(result["valid"])

    def test_vscode_workbench_wait_requires_fixture_window(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / "idle-cpu.txt"
            visible = mock.Mock(returncode=0, stdout="17\n", stderr="")
            title = mock.Mock(returncode=0, stdout="idle-cpu.txt - Visual Studio Code", stderr="")
            with mock.patch.object(benchmark.subprocess, "run", side_effect=[visible, title]) as run:
                benchmark.wait_for_vscode_workbench(fixture)
            self.assertEqual(run.call_args_list[0].args[0][:4], [
                "xdotool", "search", "--onlyvisible", "--name"
            ])

    def test_workbench_wait_rejects_missing_fixture_window(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / "idle-cpu.txt"
            with mock.patch.object(benchmark.time, "monotonic", side_effect=[0, 1]), \
                    mock.patch.object(benchmark.subprocess, "run", return_value=mock.Mock(
                        returncode=1, stdout="", stderr="")):
                with self.assertRaisesRegex(RuntimeError, "did not show the benchmark fixture"):
                    benchmark.wait_for_cursor_workbench(fixture, timeout=0.5)

    def test_workbench_wait_requires_fixture_in_visible_window_title(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / "idle-cpu.txt"
            visible = mock.Mock(returncode=0, stdout="17\n", stderr="")
            title = mock.Mock(returncode=0, stdout="idle-cpu.txt - Cursor", stderr="")
            with mock.patch.object(benchmark.subprocess, "run", side_effect=[visible, title]) as run:
                benchmark.wait_for_cursor_workbench(fixture)
            self.assertEqual(run.call_args_list[0].args[0][:4], [
                "xdotool", "search", "--onlyvisible", "--name"
            ])

    def test_idle_trial_only_launches_and_measures_the_editor(self):
        editor = benchmark.load_editor("basic-electron")
        process = mock.Mock(pid=123, returncode=None)
        process.poll.return_value = None
        measurement = {"valid": True, "cpuUsec": 0}
        with mock.patch.object(benchmark.subprocess, "Popen", return_value=process) as popen, \
                mock.patch.object(benchmark, "command_for", return_value=["editor"]), \
                mock.patch.object(benchmark, "cgroup_measurement", return_value=None), \
                mock.patch.object(benchmark, "process_measurement", return_value=measurement) as sample, \
                mock.patch.object(benchmark, "terminate_process_group"):
            result = benchmark.trial(editor, settle_seconds=0, sample_seconds=180)

        command = popen.call_args.args[0]
        self.assertTrue(result["valid"])
        self.assertEqual(sample.call_args.args, (process, 180))
        self.assertNotIn("xdotool", command)
        self.assertNotIn("ydotool", command)



class RscodeBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.editor = benchmark.load_editor("rscode")

    def test_rscode_command_launches_native_binary_with_isolated_profile(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / ".tmp/apps/rscode" / self.editor["binary"]
            binary.parent.mkdir(parents=True)
            binary.touch()
            with mock.patch.object(benchmark, "ROOT", root):
                command = benchmark.command_for(self.editor, root / "home")
        self.assertEqual(command[0], str(binary))
        self.assertEqual(Path(command[0]).name, "rscode")
        self.assertEqual(command[command.index("--user-data-dir") + 1], str(root / "home/profile"))
        self.assertEqual(command[command.index("--extensions-dir") + 1], str(root / "home/extensions"))
        self.assertIn("--disable-extensions", command)
        self.assertNotIn("--no-sandbox", command)
        self.assertNotIn("--disable-gpu", command)

    def test_rscode_trial_uses_vscode_settings_and_fixture_window(self):
        process = mock.Mock(pid=123, returncode=None)
        process.poll.return_value = None
        measurement = {"valid": True, "cpuUsec": 0}

        def launch(command, **_kwargs):
            settings = Path(command[command.index("--user-data-dir") + 1]) / "User/settings.json"
            self.assertEqual(benchmark.json.loads(settings.read_text()), benchmark.VSCODE_SETTINGS)
            return process

        with mock.patch.object(benchmark.subprocess, "Popen", side_effect=launch), \
                mock.patch.object(benchmark, "command_for", side_effect=lambda _editor, home: [
                    "rscode", "--user-data-dir", str(home / "profile")
                ]), \
                mock.patch.object(benchmark, "wait_for_vscode_workbench") as wait, \
                mock.patch.object(benchmark, "cgroup_measurement", return_value=None), \
                mock.patch.object(benchmark, "process_measurement", return_value=measurement), \
                mock.patch.object(benchmark, "terminate_process_group"):
            result = benchmark.trial(self.editor, settle_seconds=0, sample_seconds=1)

        self.assertTrue(result["valid"])
        self.assertEqual(wait.call_count, 2)
        self.assertEqual(wait.call_args.kwargs["name"], "RSCode")

    def test_rscode_wait_names_the_editor_on_timeout(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / "idle-cpu.txt"
            with mock.patch.object(benchmark.time, "monotonic", side_effect=[0, 1]), \
                    mock.patch.object(benchmark.subprocess, "run", return_value=mock.Mock(
                        returncode=1, stdout="", stderr="")):
                with self.assertRaisesRegex(RuntimeError, "RSCode did not show the benchmark fixture"):
                    benchmark.wait_for_vscode_workbench(fixture, timeout=0.5, name="RSCode")


if __name__ == "__main__":
    unittest.main()
