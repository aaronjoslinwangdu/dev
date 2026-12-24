#!/usr/bin/env python3
"""Install this checkout's macOS tools and link its dotfiles."""

from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOTFILES = ROOT / "dotfiles"
HOMEBREW_PREFIXES = (Path("/opt/homebrew/bin"), Path("/usr/local/bin"))
HOMEBREW_INSTALLER = "https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"
LEGACY_START = b"# --- dev-env config start ---"
LEGACY_END = b"# --- dev-env config end ---"
# Fingerprint of the old installer's stock block, excluding line-ending differences.
LEGACY_HASH = "6fdea73c74f4b1bb2a0cc58fa789af04adf2eeaba1144280c96d7e4e8a2d60ca"
ZSH_TAG = b"# dev-macos-setup"


class SetupError(Exception):
    pass


def env_dir(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    if not value:
        return default
    path = Path(value)
    if not path.is_absolute():
        raise SetupError(f"{name} must be an absolute path: {path}")
    return path


def destination(path: Path) -> Path:
    # Honor symlinked parent directories without following the file being managed.
    return path.parent.resolve() / path.name


def snapshot(path: Path) -> list[int] | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return [info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns]


def content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def installed(path: Path, kind: str, expected: str) -> bool:
    if kind == "link":
        return path.is_symlink() and os.readlink(path) == expected
    info = snapshot(path)
    return info is not None and stat.S_ISREG(info[2]) and content_hash(path.read_bytes()) == expected


@dataclass
class Change:
    path: Path
    original: list[int] | None
    kind: str
    expected: str
    description: str
    content: bytes | None = None

    def record(self) -> dict:
        return {"path": str(self.path), "original": self.original,
                "kind": self.kind, "expected": self.expected}

    def install(self) -> None:
        if self.kind == "link":
            self.path.symlink_to(self.expected)
            return
        # Publish the whole file at once, without replacing anything that appeared in the meantime.
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
            staged = Path(tmp.name)
            try:
                tmp.write(self.content)
                tmp.flush()
                if self.original is not None:
                    os.fchmod(tmp.fileno(), stat.S_IMODE(self.original[2]))
                os.link(staged, self.path)
            finally:
                staged.unlink()


def legacy_span(lines: list[bytes]) -> tuple[int, int] | None:
    starts = [i for i, line in enumerate(lines) if line == LEGACY_START]
    ends = [i for i, line in enumerate(lines) if line == LEGACY_END]
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise SetupError("Found malformed legacy config markers in .zshrc; review them before applying.")
    return starts[0], ends[0] + 1


def zsh_change(path: Path) -> Change | None:
    original = snapshot(path)
    if original is not None and not stat.S_ISREG(original[2]):
        raise SetupError(f"Won't edit a non-regular .zshrc: {path}")
    content = path.read_bytes() if original is not None else b""
    source = DOTFILES / ".zshrc"
    hook = os.fsencode(f"source {shlex.quote(str(source))} ") + ZSH_TAG
    lines = content.splitlines()
    managed = [line for line in lines if line.endswith(ZSH_TAG)]
    if managed == [hook]:
        return None
    if managed:
        raise SetupError(f"Found a different setup hook in {path}; review it before applying.")

    span = legacy_span(lines)
    description = "Add setup hook"
    if span:
        start, end = span
        if content_hash(b"\n".join(lines[start:end])) != LEGACY_HASH:
            raise SetupError(f"Legacy block in {path} has local edits; review it and remove its markers first.")
        kept = content.splitlines(keepends=True)
        content = b"".join(kept[:start] + [hook + b"\n"] + kept[end:])
        description = "Replace unchanged legacy block with a source hook"
    else:
        if content and not content.endswith(b"\n"):
            content += b"\n"
        content += hook + b"\n"
    return Change(path, original, "file", content_hash(content), description, content)


def plan(home: Path, config: Path, replace: bool) -> tuple[list[Change], list[Path]]:
    links = {
        config / "nvim": DOTFILES / ".config/nvim",
        home / ".hammerspoon/init.lua": DOTFILES / ".hammerspoon/init.lua",
        home / ".tmux.conf": DOTFILES / ".tmux.conf",
        home / ".ideavimrc": DOTFILES / ".ideavimrc",
    }
    zshrc = env_dir("ZDOTDIR", home) / ".zshrc"
    changes, conflicts = [], []
    for path, source in links.items():
        path = destination(path)
        if path.is_relative_to(ROOT) or not source.exists():
            raise SetupError(f"Unsafe or missing link source/destination: {path} -> {source}")
        if installed(path, "link", str(source)):
            continue
        original = snapshot(path)
        if original is not None and not replace:
            conflicts.append(path)
        else:
            changes.append(Change(path, original, "link", str(source), "Link"))
    zshrc = destination(zshrc)
    if zshrc.is_relative_to(ROOT):
        raise SetupError(f"Refusing to edit a .zshrc inside the checkout: {zshrc}")
    shell_change = zsh_change(zshrc)
    if shell_change:
        changes.append(shell_change)
    return changes, conflicts


def verify_destination(path: Path) -> None:
    if destination(path) != path:
        raise SetupError(f"A parent directory has changed since planning: {path}")


@contextmanager
def state_lock(root: Path):
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (root / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SetupError("Another setup or rollback is already running.") from error
        yield


def apply_configs(changes: list[Change], state: Path) -> None:
    parents = set()
    backup_device = state.parent.stat().st_dev
    for change in changes:
        path = change.path
        verify_destination(path)
        if snapshot(path) != change.original:
            raise SetupError(f"Changed since planning: {path}. Preview again before applying.")
        if change.original is not None and change.original[0] != backup_device:
            raise SetupError(f"Can't safely back up across volumes: {path}")
        parent = path.parent
        while not parent.exists():
            parents.add(parent)
            parent = parent.parent
        if not parent.is_dir():
            raise SetupError(f"Not a directory: {parent}")

    ordered_parents = sorted(parents, key=lambda path: (len(path.parts), path))
    # This directory is also an exclusive claim on the active deployment.
    state.mkdir(parents=True, mode=0o700)
    manifest = {
        "changes": [change.record() for change in changes],
        "parents": [str(path) for path in ordered_parents],
    }
    (state / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Config backups and rollback record: {state}", flush=True)

    for path in ordered_parents:
        path.mkdir()
    for index, change in enumerate(changes):
        verify_destination(change.path)
        if snapshot(change.path) != change.original:
            raise SetupError(f"Changed while applying: {change.path}")
        if change.original is not None:
            # Rename preserves the original inode, permissions, metadata, and symlinks.
            # If the destination is on another volume, this fails without deleting it.
            change.path.rename(state / f"backup-{index}")
        change.install()


def rollback_action(record: dict, backup: Path) -> tuple[Path, bool, bool]:
    path = Path(record["path"])
    verify_destination(path)
    original = record["original"]
    current = snapshot(path)
    saved = snapshot(backup)
    if saved is None and current == original:
        return path, False, False  # Not applied, or already rolled back.
    if saved != original:
        raise SetupError(f"Backup is missing or changed for {path}; leaving it alone.")
    if current is None:
        return path, False, True  # Interrupted after backing up, before installing.
    if installed(path, record["kind"], record["expected"]):
        return path, True, saved is not None
    raise SetupError(f"Won't roll back {path}: it has changed since setup. Preserve your changes and try again.")


def rollback(state: Path) -> None:
    if snapshot(state) is None:
        print("No recorded config changes to roll back.")
        return
    manifest_path = state / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    changes = list(reversed(list(enumerate(manifest["changes"]))))
    # Check every path before changing any of them.
    for index, record in changes:
        rollback_action(record, state / f"backup-{index}")
    for index, record in changes:
        backup = state / f"backup-{index}"
        path, remove, restore = rollback_action(record, backup)
        if remove:
            path.unlink()
        if restore:
            backup.rename(path)
        if remove or restore:
            print(f"{'Restored' if restore else 'Removed'} {path}")
    for item in reversed(manifest["parents"]):
        path = Path(item)
        verify_destination(path)
        try:
            path.rmdir()
        except OSError as error:
            if error.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST, errno.ENOTDIR):
                raise
    manifest_path.unlink()
    state.rmdir()
    print("Homebrew packages and Neovim downloads were left in place.")


def find_brew() -> str | None:
    return shutil.which("brew") or next(
        (str(folder / "brew") for folder in HOMEBREW_PREFIXES if os.access(folder / "brew", os.X_OK)),
        None,
    )


def install_packages() -> dict[str, str]:
    if subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True).returncode:
        raise SetupError("Install Apple's Command Line Tools with `xcode-select --install`, then retry.")
    brew = find_brew()
    if not brew:
        print("Homebrew was not found. Running its official installer; it may ask for confirmation.", flush=True)
        with tempfile.TemporaryDirectory(prefix="homebrew-setup-") as temp:
            installer = Path(temp) / "install.sh"
            subprocess.run(["/usr/bin/curl", "-fsSL", "--proto", "=https", "-o", str(installer),
                            HOMEBREW_INSTALLER], check=True)
            subprocess.run(["/bin/bash", str(installer)], check=True)
        brew = find_brew()
    if not brew:
        raise SetupError("Couldn't locate Homebrew after installation.")
    env = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_BUNDLE_NO_UPGRADE="1",
               HOMEBREW_NO_INSTALL_CLEANUP="1")
    env["PATH"] = str(Path(brew).parent) + os.pathsep + os.environ.get("PATH", os.defpath)
    subprocess.run([brew, "bundle", "install", "--no-upgrade", f"--file={ROOT / 'Brewfile'}"],
                   env=env, check=True)
    return env


def install_language_tools(config: Path, env: dict[str, str]) -> None:
    # Use the config just deployed, even if the invoking shell uses another NVIM_APPNAME.
    env = dict(env, XDG_CONFIG_HOME=str(config), NVIM_APPNAME="nvim")
    command = ('lua local ok, err = pcall(function() require("language_tools").install() end); '
               'if not ok then vim.api.nvim_err_writeln(tostring(err)); vim.cmd.cquit() end')
    subprocess.run(["nvim", "--headless", "-n", "-i", "NONE", "-c", command, "-c", "qa"],
                   env=env, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true", help="apply the plan")
    action.add_argument("--rollback", action="store_true", help="restore the previous configs")
    parser.add_argument("--replace", action="store_true", help="allow backing up conflicting configs")
    parser.add_argument("--config-only", action="store_true", help="skip Homebrew and Neovim installs")
    args = parser.parse_args()
    if args.rollback and (args.replace or args.config_only):
        parser.error("--rollback does not take --replace or --config-only")
    if sys.platform != "darwin":
        raise SetupError("This setup targets macOS only.")

    home = Path.home().resolve()
    state_root = home / "Library/Application Support/dev-macos-setup"
    state = state_root / "active"
    if args.rollback:
        if not state_root.exists():
            print("No recorded config changes to roll back.")
        else:
            with state_lock(state_root):
                rollback(state)
        return 0
    config = env_dir("XDG_CONFIG_HOME", home / ".config")
    changes, conflicts = plan(home, config, args.replace)
    for change in changes:
        backup = " (original will be backed up)" if change.original is not None else ""
        target = f" -> {change.expected}" if change.kind == "link" else ""
        print(f"{change.description}: {change.path}{target}{backup}")
    for path in conflicts:
        print(f"Conflict: {path} (use --replace to back it up)")
    if not changes and not conflicts:
        print("Configs are already in place.")
    if not args.config_only:
        if not find_brew():
            print("Install Homebrew with its official installer.")
        print(f"Install missing packages from {ROOT / 'Brewfile'} (no upgrades requested).")
        print("Install missing Neovim language servers and Tree-sitter parsers.")
    pending = bool(changes and snapshot(state) is not None)
    if pending:
        print(f"A previous config transaction exists at {state}; roll it back before changing configs.")
    if not args.apply:
        print("Preview only. Pass --apply to make changes.")
        return 0
    if conflicts or pending:
        raise SetupError("Nothing was changed. Resolve the conflicts above before applying.")

    sys.stdout.flush()
    with state_lock(state_root):
        if changes and snapshot(state) is not None:
            raise SetupError("A config transaction appeared since planning; preview again.")
        env = install_packages() if not args.config_only else None
        if changes:
            try:
                apply_configs(changes, state)
            except (Exception, KeyboardInterrupt):
                if (state / "manifest.json").is_file():
                    print("Config apply interrupted. Run --rollback to recover the original configs.", file=sys.stderr)
                raise
        if env is not None:
            install_language_tools(config, env)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (SetupError, OSError, subprocess.CalledProcessError, ValueError) as error:
        sys.exit(f"Setup failed: {error}")
    except KeyboardInterrupt:
        sys.exit(130)
