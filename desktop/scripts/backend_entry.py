"""PyInstaller entry point: the frozen backend runs the normal CLI (`... desktop --port 0`)."""

import multiprocessing

from scholarflow.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
