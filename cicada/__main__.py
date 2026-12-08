if __package__:
    from .cli import main
else:  # PyInstaller executes this file as a top-level script
    from cicada.cli import main

if __name__ == "__main__":  # pragma: no cover
    # Frozen apps may spawn helper processes (resource tracker, CUDA); let
    # PyInstaller intercept them instead of parsing their argv as CLI commands.
    import multiprocessing

    multiprocessing.freeze_support()
    raise SystemExit(main())
