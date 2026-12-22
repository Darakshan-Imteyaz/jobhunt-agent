"""Frozen-app entry point (PyInstaller)."""
import multiprocessing
import sys

from jobagent.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
