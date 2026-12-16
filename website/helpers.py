"""Install the pinned gallery's optional unit converter in a fresh browser bundle."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from catalog import checked

BASIC_UNITS = "6a29366e933d0b0e268a66cbb5f67ce90e5759544f23ee2cc66df4c853a2e83d"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("site", type=Path)
    args = parser.parse_args()
    run = json.loads((args.candidate / "run.json").read_text())
    source = checked(
        Path(run["provenance"]["corpus_root"]), "sources/units/basic_units.py", BASIC_UNITS
    )
    with ZipFile(args.site / "engine/packages.zip", "a") as pkg:
        if "basic_units.py" not in pkg.namelist():
            pkg.write(source, "basic_units.py")
