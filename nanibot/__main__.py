"""Start the bot or validate local settings without a network connection."""
import argparse
import logging
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

from .config import ConfigError, read_settings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-config", action="store_true", help="Check local configuration without logging in.")
    args = parser.parse_args(argv)
    load_dotenv(Path(".env"), override=False)
    try:
        settings = read_settings(os.environ)
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 2
    if args.check_config:
        print("Configuration is valid (no live services contacted).")
        return 0
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    # Third-party exceptions and debug output may contain private URLs or headers.
    for name in ("discord", "wavelink", "aiohttp"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)
    try:
        from .bot import NaniBot
        NaniBot(settings).run(settings.token, log_handler=None)
    except KeyboardInterrupt:
        pass
    except Exception:
        print("Bot startup/runtime failed. Check local configuration, service availability, and Discord intents.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
