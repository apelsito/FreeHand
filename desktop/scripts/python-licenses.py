"""Include build/runtime license files while leaving local install metadata out of the bundle."""
from importlib.metadata import distributions
from pathlib import Path
import shutil
import sys


def main():
    bundle = Path(sys.argv[1]) / "_internal"
    target = bundle / "licenses"
    target.mkdir(exist_ok=True)
    python_home = Path(sys.base_prefix)
    for name in ("LICENSE.txt", "LICENSE"):
        source = python_home / name
        if source.is_file():
            shutil.copyfile(source, target / "Python.txt")
            break
    else:
        raise SystemExit("Cannot find the CPython license in " + str(python_home))
    for dist in distributions():
        name = dist.metadata["Name"]
        for file in dist.files or []:
            if ".dist-info" not in file.parts[0] or not any(
                part.lower().startswith(("license", "copying", "notice")) for part in file.parts[1:]
            ):
                continue
            license_path = Path(dist.locate_file(file))
            if license_path.is_file():
                dest = target / name / Path(*file.parts[1:])
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(license_path, dest)
    for metadata in bundle.rglob("direct_url.json"):
        if metadata.parent.name.endswith(".dist-info"):
            metadata.unlink()


if __name__ == "__main__":
    main()
