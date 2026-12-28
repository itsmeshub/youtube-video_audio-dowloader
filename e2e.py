import subprocess
import sys
import time
import urllib.request
from pathlib import Path

Path("screens").mkdir(exist_ok=True)
p = subprocess.Popen([sys.executable, "test_video.py", "browser"])
try:
    for _ in range(40):
        if p.poll() != None:
            raise RuntimeError("Test server exited")
        try:
            urllib.request.urlopen(
                "http://127.0.0.1:8766/api/ready", timeout=0.3
            ).close()
            break
        except OSError:
            time.sleep(0.3)
    subprocess.run(["node", "smoke.cjs"], check=True)
finally:
    Path("work").mkdir(exist_ok=True)
    Path("work/stop-fixture").touch()
    p.wait(timeout=10)
    Path("work/stop-fixture").unlink(missing_ok=True)
