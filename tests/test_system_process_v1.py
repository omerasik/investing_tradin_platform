"""What the system says about processes."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from trade_platform.system_process_v1 import MEASURES_V1, alive_v1, cpu_seconds_v1, memory_mb_v1


class SystemProcessTests(unittest.TestCase):
    def test_a_running_process_is_alive_and_an_ended_one_is_not(self) -> None:
        self.assertTrue(alive_v1(os.getpid()))
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        self.assertFalse(alive_v1(child.pid))

    def test_measures_are_given_where_the_system_has_them(self) -> None:
        if MEASURES_V1["memory"]:
            self.assertGreater(memory_mb_v1([]), 1)
        self.assertGreater(cpu_seconds_v1(), 0)


if __name__ == "__main__":
    unittest.main()
