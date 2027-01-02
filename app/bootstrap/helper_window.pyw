"""Private, one-shot entry point for the read-only Windows shortcut guide."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
sys.dont_write_bytecode = True


def report_failure(exc):
    # pythonw has no console. Keep diagnostics local, without arguments or
    # source lines from a project. Also cover import and argument failures.
    import ctypes
    import tempfile
    import traceback
    detail = type(exc).__name__ + ': ' + str(exc)[:400]
    if isinstance(exc, SystemExit):
        detail = 'Invalid Helper arguments'
    try:
        frames = traceback.extract_tb(exc.__traceback__)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', delete=False,
                                         prefix='AHKMap_Helper_', suffix='.log') as log:
            print(sys.version, type(exc).__name__, getattr(exc, 'winerror', ''), file=log)
            for frame in frames:
                print(Path(frame.filename).name, frame.lineno, frame.name, file=log)
        detail += '\n\nLog: ' + log.name
    except OSError:
        pass
    ctypes.windll.user32.MessageBoxW(None, detail, 'AutoHotkey Map · Helper', 0x10010)


if __name__ == '__main__':
    try:
        from core.helper_model import options, project_entry
        from core.helper_win32 import show
        args = options(sys.argv[1:])
        show(args, project_entry(args.project))
    except (Exception, SystemExit) as exc:
        report_failure(exc)
        sys.exit(1)
