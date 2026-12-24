# Lets the service run with "python -m catalog_ingest", without installing it.

import sys

from .cli import main

sys.exit(main())
