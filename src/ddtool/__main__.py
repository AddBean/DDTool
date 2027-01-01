from __future__ import annotations

import sys
from pathlib import Path

if __name__ == "__main__" and sys.argv[1:2] == ["--cli"]:
    from ddtool.cli import main as cli_main

    del sys.argv[1]
    raise SystemExit(cli_main())

from ddtool.config import APP_TITLE, load_config
from ddtool.icon import create_tray_icon
from ddtool.phone_mirror import check_scrcpy, resolve_scrcpy_path, run_mirror_smoke_test


def smoke_test() -> int:
    config = load_config()
    icon = create_tray_icon()
    if icon.size != (64, 64):
        print("Unexpected tray icon size.", file=sys.stderr)
        return 1
    scrcpy = resolve_scrcpy_path(config)
    if not scrcpy:
        print("scrcpy was not found.", file=sys.stderr)
        return 1
    check_error = check_scrcpy(scrcpy)
    if check_error:
        print(check_error, file=sys.stderr)
        return 1
    print(f"{APP_TITLE} smoke test passed.")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--remove-install-integrations"] and sys.platform == "win32" and getattr(sys, "frozen", False):
        from ddtool.autostart import remove_install_registration
        from ddtool.shell_shortcuts import ShortcutConfig
        from ddtool.windows_shortcuts import apply_registration

        executable = Path(sys.executable).resolve()
        apply_registration(ShortcutConfig(), executable, only_matching=True)
        remove_install_registration(executable)
        from ddtool.cli_install import install
        install(False)
        raise SystemExit(0)
    if sys.argv[1:] == ["--smoke-test"]:
        raise SystemExit(smoke_test())
    if sys.argv[1:] == ["--mirror-smoke-test"]:
        raise SystemExit(run_mirror_smoke_test(load_config()))
    windows_bundle = sys.platform == "win32" and getattr(sys, "frozen", False)
    if windows_bundle:
        import os
        from ddtool import win_runtime

    try:
        if windows_bundle:
            win_runtime.prepare_startup()
        from ddtool.tray_app import main, ui_smoke_test
    except Exception:
        if windows_bundle:
            win_runtime.startup_failure()
            # Do not block rollback on PyInstaller's modal traceback dialog.
            if os.environ.get("DDTOOL_UPDATE_JOB"):
                raise SystemExit(1)
        raise
    raise SystemExit(ui_smoke_test() if sys.argv[1:] == ["--ui-smoke-test"] else main())
