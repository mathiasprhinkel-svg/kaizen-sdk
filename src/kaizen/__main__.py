# SPDX-License-Identifier: Apache-2.0
"""`python -m kaizen …`: die KAIZEN-Kommandozeile (als Unterpaket eines Wirtsprogramms `python -m <wirt>.kaizen …`)."""
from .cli import main

raise SystemExit(main())
