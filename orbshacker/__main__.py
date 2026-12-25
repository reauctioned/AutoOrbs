"""Entry point for `python -m orbshacker`."""

import sys

if "--stub-mode" in sys.argv:
    from .core.stub_window import run_stub_loop
    try:
        idx = sys.argv.index("--stub-mode")
        secs = max(1, int(sys.argv[idx + 1]))
        title = sys.argv[idx + 2] if len(sys.argv) > idx + 2 else "Game"
    except (ValueError, IndexError):
        secs = 900
        title = "Game"
    run_stub_loop(secs, title=title)
elif "--timer-mode" in sys.argv:
    from .timer import run_timer
    run_timer()
elif "--cli" in sys.argv:
    from .main import main
    main()
else:
    from .gui import launch_gui
    sys.exit(launch_gui(headless_url_only="--headless-url" in sys.argv))
