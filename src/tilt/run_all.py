"""Run the whole analysis after data collection: pipeline + notebooks (outputs saved in place).

Run:  python -m tilt.run_all                      # preprocess, anonymize, features, notebooks 01-04
      python -m tilt.run_all --skip-pipeline      # notebooks only
      python -m tilt.run_all --notebooks 02 03    # selected notebooks only
      $env:N_SIM = "5"; python -m tilt.run_all    # quick run of the simulation notebook
"""
from __future__ import annotations

import argparse
import logging
import time

import nbformat
from nbconvert.preprocessors import ExecutePreprocessor

from . import anonymize, config, features, preprocess

log = logging.getLogger(__name__)
NB_DIR = config.ROOT / "notebooks"


def run_notebook(path) -> None:
    t = time.time()
    nb = nbformat.read(path, as_version=4)
    ExecutePreprocessor(timeout=None, kernel_name="python3").preprocess(
        nb, {"metadata": {"path": str(NB_DIR)}})
    nbformat.write(nb, path)
    log.info("%s done in %.0fs", path.name, time.time() - t)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip-pipeline", action="store_true")
    parser.add_argument("--notebooks", nargs="*", default=None,
                        help="notebook prefixes to run, e.g. 01 02 (default: all)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if not args.skip_pipeline:
        for step in (preprocess, anonymize, features):
            log.info("== %s", step.__name__)
            step.main()

    for path in sorted(NB_DIR.glob("*.ipynb")):
        if args.notebooks is None or any(path.name.startswith(p) for p in args.notebooks):
            log.info("== %s", path.name)
            run_notebook(path)


if __name__ == "__main__":
    main()
