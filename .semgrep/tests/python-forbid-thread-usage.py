import concurrent.futures
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import threading
from threading import Thread

from xcp_storage.utils.thread import ThreadGroup

# ------------------------------------------------------------------------------
# Thread.
# ------------------------------------------------------------------------------

def start_threads(target) -> None:
    # ruleid: python-forbid-thread-usage
    threading.Thread(target=target).start()
    # ruleid: python-forbid-thread-usage
    Thread(target=target, daemon=True).start()
    # ok: python-forbid-thread-usage
    threading.Event().set()
    # ok: python-forbid-thread-usage
    threading.current_thread()
    with ThreadGroup() as thread_group:
        # ok: python-forbid-thread-usage
        thread_group.start(target)

# ------------------------------------------------------------------------------
# Timer.
# ------------------------------------------------------------------------------

def start_timer(target) -> None:
    # ruleid: python-forbid-thread-usage
    threading.Timer(1.0, target).start()

# ------------------------------------------------------------------------------
# Thread subclass, started without a direct `threading.Thread(...)` call.
# ------------------------------------------------------------------------------

# ruleid: python-forbid-thread-usage
class Worker(threading.Thread):
    pass

class Mixin:
    pass

# ruleid: python-forbid-thread-usage
class MixedWorker(Mixin, Thread):
    pass

# ok: python-forbid-thread-usage
class NotAThread(Mixin):
    pass

# ------------------------------------------------------------------------------
# Thread pool.
# ------------------------------------------------------------------------------

def run_in_pool(target, loop) -> None:
    # ruleid: python-forbid-thread-usage
    concurrent.futures.ThreadPoolExecutor(max_workers=1)
    # ruleid: python-forbid-thread-usage
    ThreadPoolExecutor()
    # ok: python-forbid-thread-usage
    ProcessPoolExecutor()
    # ok: python-forbid-thread-usage
    loop.run_in_executor(None, target)
