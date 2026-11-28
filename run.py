#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from attendance_alarm.__main__ import main  # noqa: E402

sys.exit(main())
