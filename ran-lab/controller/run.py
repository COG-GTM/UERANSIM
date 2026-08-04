"""Entry point: python -m controller.run --scenario scenarios/baseline.yaml"""

import sys

from .runner import main

if __name__ == "__main__":
    sys.exit(main())
