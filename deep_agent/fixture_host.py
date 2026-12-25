"""Integration-test host with a synthetic child process, never a local simulator."""

import os
import sys
from pathlib import Path

import uvicorn

from . import agent, simulation
from .api import create_app
from .storage import Settings

if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    assert "fixture-" in root.name and root.parent == Path(__file__).resolve().parent
    agent.HERE = root
    env = dict(os.environ, AFSIM_MISSION_EXE=sys.executable, AFSIM_WINDOWS_RUN_DIR=str(root / "staging"))
    original = simulation.execute

    async def fixture(command, folder, prefix, timeout):
        assert command[:2] == [sys.executable, "-es"]
        assert (folder / "scenario.txt").is_file()
        if (root / "wait-for-cancel").is_file():
            return await original(
                [
                    sys.executable,
                    "-c",
                    "import os, sys, time; from pathlib import Path; "
                    "Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(25)",
                    str(root / "child-pid"),
                ],
                folder,
                prefix,
                timeout,
            )
        return await original(
            [sys.executable, "-c", "print('WSF Version: 1.2.3')"], folder, prefix, timeout
        )

    simulation.execute = fixture
    uvicorn.run(create_app(Settings(root, env)), host="127.0.0.1", port=0, access_log=False)
