"""Deployment helpers using only the Python standard library."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path

REQUIRED = {"kiosk-backend.tar.gz", "kiosk-frontend.tar.gz", "docker-compose.yml"}
SEEDS = ("seed/kiosk.db", "data/kiosk.db")  # New and legacy bundle layouts.
FILES = REQUIRED | {"deploy-offline.sh", "scripts/offline.py", "SHA256SUMS", *SEEDS}
DIRECTORIES = {"kiosk-app", "kiosk-app/data", "kiosk-app/scripts", "kiosk-app/seed"}


def unpack(archive, destination):
    seen = set()
    with tarfile.open(archive, "r|gz") as source:
        for member in source:
            if member.isdir() and member.name in DIRECTORIES:
                continue
            prefix = "kiosk-app/"
            name = member.name[len(prefix):]
            if (
                not member.name.startswith(prefix)
                or name not in FILES
                or not member.isfile()
                or name in seen
            ):
                raise ValueError(f"Unexpected or duplicate archive entry: {member.name!r}")
            seen.add(name)
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = source.extractfile(member)
            if data is None:
                raise ValueError(f"Unable to read archive entry: {member.name!r}")
            with data, path.open("xb") as output:
                shutil.copyfileobj(data, output)


def verify(directory, verify_checksums, staged):
    for name in REQUIRED:
        path = directory / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing regular bundle file: {name}")
    if not verify_checksums:
        return
    manifest = directory / "SHA256SUMS"
    if not manifest.is_file() or manifest.is_symlink():
        raise ValueError("Missing SHA256SUMS (use --no-verify only for a trusted bundle)")
    checksums = {}
    for line in manifest.read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        if not match:
            raise ValueError("Invalid line in SHA256SUMS")
        digest, name = match.groups()
        if name not in FILES - {"SHA256SUMS"} or name in checksums:
            raise ValueError(f"Unexpected or duplicate checksum entry: {name!r}")
        checksums[name] = digest.lower()
    must_cover = REQUIRED.copy()
    # Do not accept an unchecked seed from an archive. An existing unpacked
    # installation can have a live database or a seed from an older bundle.
    if staged:
        must_cover.update(name for name in FILES - {"SHA256SUMS"} if (directory / name).is_file())
    if not must_cover <= checksums.keys():
        raise ValueError("SHA256SUMS does not cover all required bundle files")
    if all(name in checksums for name in SEEDS):
        raise ValueError("Bundle has two database seeds")
    for name, digest in checksums.items():
        path = directory / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing regular checksummed file: {name}")
        with path.open("rb") as stream:
            actual = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                actual.update(chunk)
        if actual.hexdigest() != digest:
            raise ValueError(f"Checksum mismatch: {name}")


def seed(directory, verify_checksums):
    names = {line[66:] for line in manifest_lines(directory)} if verify_checksums else FILES
    for name in SEEDS:
        path = directory / name
        if name in names and path.is_file() and not path.is_symlink():
            print(name)
            return


def manifest_lines(directory):
    return (directory / "SHA256SUMS").read_text(encoding="ascii").splitlines()


def deployed_manifest(directory):
    # The seed is used only during installation. A mutable live database must
    # never be part of the installed bundle's checksum manifest.
    for line in manifest_lines(directory):
        if line[66:] not in SEEDS:
            print(line)


def install_seed(source, destination):
    with tempfile.NamedTemporaryFile(dir=destination.parent) as staged:
        with source.open("rb") as seed_database:
            shutil.copyfileobj(seed_database, staged)
        staged.flush()
        try:
            os.link(staged.name, destination)
        except FileExistsError:
            pass  # The destination remains authoritative.


def open_read_only(path):
    # Don't create an empty DB if the source disappears. Keep WAL visible.
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def backup(database, destination):
    with closing(open_read_only(database)) as source, closing(sqlite3.connect(destination)) as output:
        source.backup(output)
        # A standalone snapshot must not depend on WAL/SHM sidecars.
        output.execute("PRAGMA journal_mode=DELETE").fetchone()


def has_pins(database):
    with closing(open_read_only(database)) as source:
        fields = source.execute("PRAGMA table_info(customers)")
        if not any(field[1] == "pin_hash" for field in fields):
            return False  # Older kiosk databases predate customer PINs.
        return source.execute(
            "SELECT 1 FROM customers WHERE pin_hash IS NOT NULL AND pin_hash <> '' LIMIT 1"
        ).fetchone() is not None


def key_available(keyfile):
    if not keyfile.is_file() or keyfile.is_symlink():
        return False
    if keyfile.stat().st_mode & 0o077:
        raise ValueError("Restrict data/pin_pepper.key permissions to its owner before deploying")
    return len(keyfile.read_text(encoding="utf-8").strip()) >= 32


def compose_key_available():
    config = json.load(sys.stdin)
    value = config["services"]["backend"].get("environment", {}).get("PIN_PEPPER")
    if value and len(value) < 32:
        raise ValueError("PIN_PEPPER must be at least 32 characters")
    return bool(value)


def main():
    command, *args = sys.argv[1:]
    if command == "unpack":
        unpack(Path(args[0]), Path(args[1]))
    elif command == "verify":
        verify(Path(args[0]), args[1] == "1", args[2] == "1")
    elif command == "seed":
        seed(Path(args[0]), args[1] == "1")
    elif command == "deployed-manifest":
        deployed_manifest(Path(args[0]))
    elif command == "install-seed":
        install_seed(Path(args[0]), Path(args[1]))
    elif command == "backup":
        backup(Path(args[0]), Path(args[1]))
    elif command == "has-pins":
        print(int(has_pins(Path(args[0]))))
    elif command == "key-available":
        print(int(key_available(Path(args[0]))))
    elif command == "compose-key-available":
        print(int(compose_key_available()))
    else:
        raise ValueError(f"Unknown operation: {command}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, tarfile.TarError) as error:
        sys.exit(f"Offline deployment: {error}")
