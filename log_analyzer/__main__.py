"""Enable `python -m log_analyzer` as an alias for the installed CLI."""

from .cli import cli


if __name__ == "__main__":
    raise SystemExit(cli())
