"""Stop an isolated ingestion process group if its UI manager disappears."""
import os
import signal
import threading

from .cli import main


def watch_parent():
    parent = int(os.environ["SME_JOB_PARENT_PID"])
    while True:
        threading.Event().wait(1)
        if os.getppid() != parent:
            if os.name == "posix":
                os.killpg(os.getpgrp(), signal.SIGTERM)
            os._exit(143)


if __name__ == "__main__":
    def interrupt(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    if os.environ.get("SME_JOB_PARENT_PID"):
        threading.Thread(target=watch_parent, daemon=True).start()
    main()
