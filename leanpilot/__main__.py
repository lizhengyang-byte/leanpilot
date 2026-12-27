"""允许通过 `python -m leanpilot` 启动。"""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())