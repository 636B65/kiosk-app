"""Integration tests of the offline shell entry points without a Docker daemon."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OfflineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("build-offline.sh", "deploy-offline.sh", "docker-compose.yml", "scripts/offline.py"):
            destination = self.root / name
            destination.parent.mkdir(exist_ok=True)
            shutil.copy2(ROOT / name, destination)
        self.docker_log = self.root / "docker.log"
        fakebin = self.root / "bin"
        fakebin.mkdir()
        fake_docker = fakebin / "docker"
        fake_docker.write_text(
            "#!/usr/bin/env bash\n"
            'printf "%s\\n" "$*" >> "$DOCKER_LOG"\n'
            'for arg in "$@"; do\n'
            '  case "$arg" in type=docker,dest=*) printf "test image" > "${arg#type=docker,dest=}";; esac\n'
            'done\n'
            'if [[ "$*" == *"config --format json"* ]]; then printf "%s\\n" "$COMPOSE_CONFIG"; fi\n'
        )
        fake_docker.chmod(0o700)
        self.env = {
            **os.environ,
            "PATH": f"{fakebin}:{os.environ['PATH']}",
            "DOCKER_LOG": str(self.docker_log),
            "COMPOSE_CONFIG": json.dumps({"services": {"backend": {"environment": {}}}}),
        }
        self.archive = self.root / "offline" / "kiosk-app.tar.gz"
        self.target = self.root / "kiosk-app"

    def run_script(self, script, *args):
        return subprocess.run(
            [str(self.root / script), *args],
            cwd=self.root, env=self.env, text=True, capture_output=True, timeout=30, check=False,
        )

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def database(self, path, *, pin=False, user="seed-customer"):
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        self.addCleanup(connection.close)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE customers (username TEXT, pin_hash TEXT)")
        connection.execute("INSERT INTO customers VALUES (?, ?)", (user, "test-pin-hash" if pin else None))
        connection.commit()
        return connection

    def read_user(self, path):
        with closing(sqlite3.connect(path)) as connection:
            return connection.execute("SELECT username FROM customers").fetchone()[0]

    def test_wal_seed_requires_separately_transferred_pepper(self):
        source = self.root / "data/kiosk.db"
        self.database(source, pin=True)
        self.assertTrue(source.with_name("kiosk.db-wal").is_file())
        result = self.run_script("build-offline.sh", "amd64", "--include-data")
        self.assert_ok(result)
        self.assertIn("Transfer the original", result.stderr)
        with tarfile.open(self.archive) as source_archive:
            names = source_archive.getnames()
        self.assertIn("kiosk-app/seed/kiosk.db", names)
        self.assertFalse(any("pepper" in name or name.endswith(("-wal", "-shm")) for name in names))
        deploy = self.run_script("deploy-offline.sh", str(self.archive))
        self.assertNotEqual(deploy.returncode, 0)
        self.assertIn("Transfer the original PIN_PEPPER", deploy.stderr)
        self.assertFalse(self.target.exists())
        self.assertNotIn("load -i", self.docker_log.read_text())

        pepper = self.target / "data/pin_pepper.key"
        pepper.parent.mkdir(parents=True)
        pepper.write_text("test-only-placeholder-not-a-real-secret")
        pepper.chmod(0o600)
        self.assert_ok(self.run_script("deploy-offline.sh", str(self.archive)))
        self.assertEqual(self.read_user(self.target / "data/kiosk.db"), "seed-customer")
        self.assertNotIn("seed/kiosk.db", (self.target / "SHA256SUMS").read_text())

    def test_existing_database_and_tls_are_preserved(self):
        self.database(self.root / "data/kiosk.db", user="fresh-seed")
        self.assert_ok(self.run_script("build-offline.sh", "amd64", "--include-data"))
        live = self.target / "data/kiosk.db"
        self.database(live, user="live-customer")
        old_inode = live.stat().st_ino
        tls = live.parent / "tls" / "server.crt"
        tls.parent.mkdir()
        tls.write_text("existing certificate")
        self.assert_ok(self.run_script("deploy-offline.sh", str(self.archive)))
        self.assertEqual(self.read_user(live), "live-customer")
        self.assertEqual(live.stat().st_ino, old_inode)
        self.assertEqual(tls.read_text(), "existing certificate")
        backup, = list((live.parent / "backups").glob("*.bak"))
        self.assertEqual(self.read_user(backup), "live-customer")

    def test_missing_manifest_fails_before_deploy(self):
        self.assert_ok(self.run_script("build-offline.sh", "amd64"))
        operator_copy = self.root / "operator-copy"
        with tarfile.open(self.archive) as packaged:
            packaged.extractall(operator_copy, filter="data")  # Locally built fixture.
        unpacked = operator_copy / "kiosk-app"
        (unpacked / "SHA256SUMS").unlink()
        self.docker_log.unlink()
        result = subprocess.run(
            [str(unpacked / "deploy-offline.sh")], cwd=unpacked, env=self.env,
            text=True, capture_output=True, timeout=30, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing SHA256SUMS", result.stderr)
        self.assertFalse(self.docker_log.exists())

    def test_failed_checksum_leaves_existing_installation_unchanged(self):
        source = self.root / "bundle/kiosk-app"
        source.mkdir(parents=True)
        names = ("docker-compose.yml", "kiosk-backend.tar.gz", "kiosk-frontend.tar.gz")
        digest = hashlib.sha256(b"bundle file").hexdigest()
        for name in names:
            (source / name).write_bytes(b"bundle file")
        (source / "SHA256SUMS").write_text("".join(f"{digest}  {name}\n" for name in names))
        (source / "docker-compose.yml").write_bytes(b"damaged during transfer")
        (self.target / "data").mkdir(parents=True)
        installed = self.target / "docker-compose.yml"
        installed.write_text("existing compose file")
        self.archive.parent.mkdir()
        with tarfile.open(self.archive, "w:gz") as packaged:
            packaged.add(source, arcname="kiosk-app")
        result = self.run_script("deploy-offline.sh", str(self.archive))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Checksum mismatch", result.stderr)
        self.assertEqual(installed.read_text(), "existing compose file")
        self.assertFalse(self.docker_log.exists())
        self.assertFalse(any(self.root.glob(".offline-stage.*")))


    def test_images_are_tagged_as_compose_expects(self):
        self.assert_ok(self.run_script("build-offline.sh", "amd64"))
        builds = [line for line in self.docker_log.read_text().splitlines() if line.startswith("buildx build")]
        self.assertEqual(len(builds), 2)
        compose = (ROOT / "docker-compose.yml").read_text()
        for name, build in zip(("kiosk/backend", "kiosk/frontend"), builds, strict=True):
            self.assertIn(f"image: {name}\n", compose)
            self.assertIn(f"--tag {name}:latest ", build)
        self.assert_ok(self.run_script("deploy-offline.sh", str(self.archive)))
        self.assertIn("compose up -d --force-recreate --no-build --pull never", self.docker_log.read_text())


if __name__ == "__main__":
    unittest.main()
