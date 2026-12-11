import sys

from backend import recorder
from backend.dumps import HELPER_FLAG, run_helper
from backend.server import run_dashboard


def refresh_recorder():
    try:
        if recorder.is_enabled():
            recorder.enable()
    except OSError:
        pass


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == HELPER_FLAG:
        run_helper(sys.argv[2])
    elif sys.argv[1:] == [recorder.RECORD_FLAG]:
        recorder.run_recorder()
    else:
        refresh_recorder()
        run_dashboard()
