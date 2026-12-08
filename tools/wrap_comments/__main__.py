"""`python -m wrap_comments`: the comment wrapper's command (cli.main)."""

import sys

from wrap_comments.cli import main

sys.exit(main(sys.argv[1:]))
