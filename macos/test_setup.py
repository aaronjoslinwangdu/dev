import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import setup


@unittest.skipUnless(sys.platform == "darwin", "macOS setup")
class ConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.env = dict(os.environ, HOME=str(self.home))
        for key in ("XDG_CONFIG_HOME", "ZDOTDIR"):
            self.env.pop(key, None)

    def setup_cli(self, *args, success=True):
        result = subprocess.run(
            [sys.executable, "-B", str(setup.ROOT / "setup.py"), *args],
            env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result

    def test_preview_does_not_write(self):
        self.setup_cli()
        self.assertEqual(list(self.home.iterdir()), [])

    def test_apply_is_idempotent_and_rolls_back(self):
        zshrc = self.home / ".zshrc"
        zshrc.write_bytes(b"# local setting without a final newline")
        zshrc.chmod(0o640)
        self.setup_cli("--apply", "--config-only")
        nvim = self.home / ".config/nvim"
        self.assertTrue(nvim.is_symlink())
        self.assertTrue(zshrc.read_bytes().endswith(setup.ZSH_TAG + b"\n"))
        self.assertEqual(zshrc.stat().st_mode & 0o777, 0o640)
        applied = zshrc.read_bytes()
        self.setup_cli("--apply", "--config-only")
        self.assertEqual(zshrc.read_bytes(), applied)
        self.setup_cli("--rollback")
        self.assertFalse(nvim.parent.exists())
        self.assertEqual(zshrc.read_bytes(), b"# local setting without a final newline")
        self.assertEqual(zshrc.stat().st_mode & 0o777, 0o640)

    def test_conflicts_require_opt_in_and_restore_directories_and_broken_links(self):
        nvim = self.home / ".config/nvim"
        nvim.mkdir(parents=True)
        (nvim / "local.lua").write_text("-- local config\n")
        rc = self.home / ".tmux.conf"
        rc.symlink_to("missing-target")
        self.setup_cli("--apply", "--config-only", success=False)
        self.assertFalse((self.home / ".zshrc").exists())
        self.assertFalse((self.home / "Library").exists())
        self.setup_cli("--apply", "--config-only", "--replace")
        self.assertTrue(nvim.is_symlink())
        self.setup_cli("--rollback")
        self.assertFalse(nvim.is_symlink())
        self.assertEqual((nvim / "local.lua").read_text(), "-- local config\n")
        self.assertEqual(os.readlink(rc), "missing-target")

    def test_rollback_refuses_to_overwrite_an_edited_file(self):
        self.setup_cli("--apply", "--config-only")
        zshrc = self.home / ".zshrc"
        with zshrc.open("a") as file:
            file.write("# added after applying\n")
        self.setup_cli("--rollback", success=False)
        self.assertTrue((self.home / ".tmux.conf").is_symlink())
        self.assertIn(b"# added after applying", zshrc.read_bytes())

    def test_custom_config_directories(self):
        self.env.update(XDG_CONFIG_HOME=str(self.home / "xdg"), ZDOTDIR=str(self.home / "zsh"))
        self.setup_cli("--apply", "--config-only")
        self.assertTrue((self.home / "xdg/nvim").is_symlink())
        self.assertTrue((self.home / "zsh/.zshrc").is_file())
        self.setup_cli("--rollback")
        self.assertFalse((self.home / "xdg").exists())
        self.assertFalse((self.home / "zsh").exists())

    def test_full_apply_orders_packages_configs_and_language_tools(self):
        nvim = self.home / ".config/nvim"

        def packages():
            self.assertFalse(nvim.exists())
            return self.env

        def language_tools(config, env):
            self.assertEqual(config, self.home / ".config")
            self.assertIs(env, self.env)
            self.assertTrue(nvim.is_symlink())

        with patch.dict(os.environ, self.env, clear=True), patch.object(sys, "argv", ["setup.py", "--apply"]):
            with patch.object(setup, "install_packages", side_effect=packages) as brew:
                with patch.object(setup, "install_language_tools", side_effect=language_tools) as nvim_tools:
                    self.assertEqual(setup.main(), 0)
        brew.assert_called_once_with()
        nvim_tools.assert_called_once_with(self.home / ".config", self.env)

    def test_rollback_recovers_an_interrupted_replacement(self):
        rc = self.home / ".tmux.conf"
        rc.write_bytes(b"# original tmux config\n")
        state = self.home / "state/active"
        state.parent.mkdir()
        change = setup.Change(rc, setup.snapshot(rc), "link", "/unused", "Link")
        with patch.object(setup.Change, "install", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                setup.apply_configs([change], state)
        self.assertFalse(rc.exists())
        setup.rollback(state)
        self.assertEqual(rc.read_bytes(), b"# original tmux config\n")


if __name__ == "__main__":
    unittest.main()
