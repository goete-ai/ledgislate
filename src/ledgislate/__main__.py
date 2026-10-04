"""Module entry point, using the same composition root as the installed console script."""

from .wiring import main

if __name__ == "__main__":
    raise SystemExit(main())
