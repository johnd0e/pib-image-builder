#!/usr/bin/env python3
"""Local tests for portable host rendering and the shared download cache."""
import concurrent.futures
import hashlib
import http.server
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


host = load("host_settings", ROOT / "scripts/host-settings.py")
cache_module = load("download_cache", ROOT / "recipe/pib_download_cache.py")
trusted = load("trusted_recipe", ROOT / "scripts/install-trusted-recipe.py")


class HostTests(unittest.TestCase):
    def setUp(self):
        self.config = dict(schema_version=1, user="operator", group="builders",
                           home="/home/operator", http_state_root="/home/operator/.local/state/pib-image-http", stage_root="/srv/pib-stage",
                           cache_root="/srv/pib-cache", data_root="/srv/pib-data", authorized_keys="/srv/keys/public",
                           stage_device="/dev/sdb1", cache_device="/dev/sdb1", data_device="/dev/sdb1", http_device="/dev/sda2",
                           root_device="/dev/sda2", root_partuuid="abcd-1234")

    def render(self, name):
        return host.render((ROOT / "recipe" / name).read_text(encoding="utf-8"), name, self.config)

    def test_preflight_separates_hard_requirements_from_bootstrap_tools(self):
        import contextlib
        import io
        import platform
        from types import SimpleNamespace
        from unittest.mock import patch

        output = io.StringIO()
        with patch.object(platform, "machine", return_value="aarch64"), \
             patch.object(platform, "freedesktop_os_release",
                          return_value={"ID": "debian", "VERSION_CODENAME": "trixie"}), \
             patch.object(host, "command", return_value="ext4"), \
             patch.object(host, "require_access"), \
             patch.object(host.os, "statvfs", create=True,
                          return_value=SimpleNamespace(f_bavail=200 * 1024**3, f_frsize=1)), \
             patch.object(Path, "is_dir", return_value=True), \
             patch.object(Path, "is_char_device", return_value=False), \
             patch.object(host.shutil, "which", side_effect=lambda name: None if name == "docker" else name), \
             contextlib.redirect_stdout(output):
            host.preflight(self.config)
            with patch.object(host.shutil, "which", return_value=None):
                with self.assertRaisesRegex(ValueError, "apt-get must be available"):
                    host.preflight(self.config)
        self.assertIn("HOST_TOOL name=docker status=installed-by-bootstrap", output.getvalue())
        self.assertIn("HOST_KERNEL loop_control=missing", output.getvalue())
        self.assertIn("HOST_PREFLIGHT=PASS", output.getvalue())

    def test_pimod_host_dependencies(self):
        bootstrap = (ROOT / 'recipe/pib-bootstrap-builder').read_text(encoding='utf-8')
        check = (ROOT / 'recipe/pib-check-builder').read_text(encoding='utf-8')
        packages = bootstrap.split('docker-compose-plugin=', 1)[1].split('if [[ ! -e', 1)[0].split()
        for package in ('units', 'fdisk'):
            self.assertIn(package, packages)
        tools = check.split('for tool in ', 1)[1].split('; do', 1)[0].split()
        for tool in ('units', 'sfdisk'):
            self.assertIn(tool, tools)

    def test_host_settings(self):
        self.assertEqual(host.validate(self.config), self.config)
        for bad in (dict(self.config, unexpected="value"), dict(self.config, schema_version=True),
                    {k: v for k, v in self.config.items() if k != "user"}):
            with self.assertRaises(ValueError):
                host.validate(bad)
        for key, value in (("stage_root", "/srv/./stage"), ("cache_root", "/srv/cache with spaces"), ("root_device", "/dev/../etc/passwd"),
                           ("user", "root"), ("group", "bad;name"),
                           ("stage_root", "/tmp/../etc"), ("root_device", "$(id)")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                host.validate(dict(self.config, **{key: value}))

    @unittest.skipUnless(os.name == "posix", "Linux file permissions")
    def test_settings_permissions_and_symlinks(self):
        import stat
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "settings"
            directory.mkdir(mode=0o755)
            config = directory / "host.json"
            config.write_text(json.dumps(self.config), encoding="utf-8")
            config.chmod(0o644)
            original = Path.lstat

            def root_owned(path):
                values = list(original(path))
                values[4] = 0
                return os.stat_result(values)

            with patch.object(host, "CONFIG", config), patch.object(Path, "lstat", root_owned):
                self.assertEqual(host.load_config(), self.config)
                config.chmod(0o664)
                with self.assertRaises(ValueError):
                    host.load_config()
                config.chmod(0o644)
                directory.chmod(0o775)
                with self.assertRaises(ValueError):
                    host.load_config()
                directory.chmod(0o755)
                config.unlink()
                target = directory / "other.json"
                target.write_text(json.dumps(self.config), encoding="utf-8")
                config.symlink_to(target)
                with self.assertRaises(ValueError):
                    host.load_config()
            link = Path(tmp) / "stage-link"
            link.symlink_to(directory, target_is_directory=True)
            with self.assertRaises(ValueError):
                host.check_storage(dict(self.config, stage_root=str(link / "stage")))

    def test_storage_overlap_rejected(self):
        for cache, data in (("/srv/stage/runs/run", "/srv/data"),
                            ("/srv/data/cache", "/srv/data"),
                            ("/srv/cache", "/srv/stage/data"),
                            ("/srv", "/srv/data")):
            with self.assertRaises(ValueError):
                host.validate_locations("/srv/stage", cache, data)

    def test_host_and_target_are_separate(self):
        bootstrap = self.render("pib-bootstrap-builder")
        self.assertIn("id operator", bootstrap)
        self.assertIn("root:builders:660", bootstrap)
        self.assertNotIn("id pib ", bootstrap)
        wrapper = self.render("pib-build-control")
        self.assertIn('host_stage="$("$settings" get stage_root)"', wrapper)
        self.assertIn('--uid="$host_user" --gid="$host_group"', wrapper)
        self.assertIn('host_device="$("$settings" get root_device)"', wrapper)
        worker = self.render("pib-build-worker")
        self.assertIn("/srv/keys/public", worker)
        self.assertIn("chgrp builders", worker)
        target = self.render("pib-configure-base")
        self.assertIn("/home/pib/.ssh/authorized_keys", target)
        self.assertIn("--login pib", target)
        self.assertNotIn("/home/operator", target)

    def test_staged_helpers_use_configured_devices(self):
        for name in ("pib-prepare-payload", "pib-resolve-version", "pib-acquire-assets",
                     "pib-acquire-base-os", "pib-acquire-containers", "pib-acquire-ollama",
                     "pib-fork-prepared-run"):
            with self.subTest(name=name):
                payload = self.render(name)
                self.assertIn('[[ "$root_source" == /dev/sda2 ]]', payload)
                self.assertNotIn('^/dev/nvme[', payload)
                self.assertIn('== /dev/sdb1 ]]', payload)

    def test_refresh_uses_configured_group(self):
        rendered = host.render((ROOT / "scripts/update-pib-image-builder-helpers.sh").read_text(),
                               "update-pib-image-builder-helpers.sh", self.config)
        self.assertIn('getent group "$group"', rendered)
        self.assertIn('chown "root:$group"', rendered)
        self.assertIn('"root:$group:660"', rendered)

    def test_service_and_policy(self):
        self.assertIn("User=operator", self.render("pib-image-http.service"))
        self.assertIn("operator ALL=(root)", self.render("pib-build-control.sudoers"))
        self.assertIn("root builders -", self.render("pib-image-build-lock.conf"))

    def test_rendered_guards_and_policy(self):
        self.config["cache_policy"] = {"max_age_days": 30, "max_size_bytes": 100}
        bootstrap = self.render("pib-bootstrap-builder")
        self.assertIn('data_probe="$data_root"\n', bootstrap)
        self.assertIn('"$data_mount" == /dev/sdb1', bootstrap)
        self.assertIn('install -d -o operator -g builders -m 0750 /srv/pib-cache\n/usr/local/sbin/pib-check-builder', bootstrap)
        self.assertNotIn('check_source" install -d', bootstrap)
        wrapper = self.render("pib-build-control")
        self.assertIn('\"$settings\" check-storage', wrapper)
        self.assertIn('host_data="$("$settings" get data_root)"', wrapper)
        preparation = self.render("pib-prepare-inputs")
        self.assertIn('prune --older-than-days 30 --max-size-bytes 100 --apply', preparation)
        self.assertLess(preparation.index('pib_image_wait_lock 9 shared image-build'),
                        preparation.index('prune --older-than-days 30'))
        self.assertEqual(preparation.count('prune --older-than-days 30'), 1)
        for policy in ({"max_age_days": -1}, {"unknown": 2}, {"max_size_bytes": True}):
            with self.assertRaises(ValueError):
                host.validate(dict(self.config, cache_policy=policy))

    def test_bootstrap_does_not_execute_staged_root_code(self):
        source = (ROOT / "scripts/bootstrap-pib-host-install.sh").read_text(encoding="utf-8")
        rendered = host.render(source, "bootstrap-pib-host-install.sh", self.config)
        self.assertNotIn('bash "$recipe_target/pib-check-builder"', rendered)
        self.assertIn('/usr/local/sbin/pib-check-builder', rendered)
        self.assertIn('id operator', rendered)
        self.assertNotIn('id pib ', rendered)
        updater = host.render((ROOT / "scripts/update-pib-image-builder-helpers.sh").read_text(encoding="utf-8"),
                              "update-pib-image-builder-helpers.sh", self.config)
        self.assertIn('getent group "$group"', updater)
        self.assertIn('"root:$group:660"', updater)
        self.assertNotIn('root:pib', updater)
        recovery = host.render((ROOT / "scripts/recover-build-host-space-install.sh").read_text(encoding="utf-8"),
                               "recover-build-host-space-install.sh", self.config)
        self.assertIn('root:builders:660', recovery)
        self.assertNotIn('root:pib', recovery)
        self.assertIn('df -B1 --output=avail /srv/pib-data |', recovery)
        self.assertNotIn('df -B1 --output=avail / |', recovery)

    @unittest.skipUnless(os.name == "posix", "Linux account database")
    def test_resolve_account_and_storage(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            keys = root / "keys"
            keys.write_text("fixture", encoding="utf-8")
            account = SimpleNamespace(pw_uid=1001, pw_gid=1234, pw_dir="/home/operator")
            group = SimpleNamespace(gr_name="builders")

            def command(*args):
                if args[0] == "lsblk":
                    return "abcd-1234"
                return "/dev/sda2" if args[-1] == "/" else "/dev/sdb1"

            with patch.dict(os.environ, {"SUDO_USER": "operator"}), \
                 patch("pwd.getpwnam", return_value=account), \
                 patch("grp.getgrgid", return_value=group), \
                 patch.object(host, "command", side_effect=command), \
                 patch.object(host.subprocess, "run"):
                result = host.resolve("", str(root / "stage"), str(root / "cache"),
                                      str(keys), "abcd-1234", str(root / "data"),
                                      devices=dict(stage="/dev/sdb1", cache="/dev/sdb1", data="/dev/sdb1"), http_device="/dev/sdb1")
                self.assertEqual(result["user"], "operator")
                self.assertEqual(result["group"], "builders")
                self.assertEqual(result["cache_device"], "/dev/sdb1")
                with self.assertRaises(ValueError):
                    host.resolve("root", "", "", str(keys), "abcd-1234", "")
                with patch.dict(os.environ, {"SUDO_USER": ""}):
                    with self.assertRaises(ValueError):
                        host.resolve("", "", "", str(keys), "abcd-1234", "")

    def test_public_keys(self):
        import base64
        import struct
        keys = load("public_keys", ROOT / "recipe/pib-public-keys.py")
        raw = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + bytes(32)
        public = b"ssh-ed25519 " + base64.b64encode(raw) + b" operator\n"
        self.assertEqual(keys.validate(public), public)
        for invalid in (b"", b"-----BEGIN OPENSSH PRIVATE KEY-----", public + b"secret\n",
                        b"ssh-ed25519 YWJj"):
            with self.assertRaises((ValueError, KeyError)):
                keys.validate(invalid)

    @unittest.skipUnless(os.name == "posix", "Linux permissions")
    def test_existing_trusted_snapshot_is_revalidated(self):
        import contextlib
        import io
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            (source / "pib-build-worker").write_bytes(b"worker")
            with patch.object(trusted, "ROOT", root / "snapshots"), \
                 patch.object(trusted.os, "geteuid", return_value=0), \
                 patch.object(trusted, "ensure_root_directory", side_effect=lambda path: path.mkdir(parents=True, exist_ok=True)), \
                 patch.object(trusted, "require_root_directory"), \
                 patch.object(trusted, "require_root_file"), contextlib.redirect_stdout(io.StringIO()):
                trusted.install(source)
                trusted.install(source)
                snapshot = next((root / "snapshots").iterdir())
                (snapshot / "pib-build-worker").write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    trusted.install(source)
                (source / "pib-build-worker").write_bytes(b"new worker")
                with patch.object(trusted.shutil, "copyfile",
                                  side_effect=lambda src, dst: dst.write_bytes(b"corrupted copy")):
                    with self.assertRaises(ValueError):
                        trusted.install(source)
                self.assertEqual(len(list((root / "snapshots").iterdir())), 1)

    @unittest.skipUnless(os.name == "posix", "Linux file permissions")
    def test_trusted_snapshot_file_permissions(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "worker"
            path.write_bytes(b"worker")
            path.chmod(0o644)
            original = Path.lstat

            def root_owned(item):
                values = list(original(item))
                values[4] = 0
                return os.stat_result(values)

            with patch.object(Path, "lstat", root_owned):
                trusted.require_root_file(path)
                path.chmod(0o664)
                with self.assertRaises(ValueError):
                    trusted.require_root_file(path)
                path.chmod(0o644)
                link = Path(tmp) / "link"
                link.symlink_to(path)
                with self.assertRaises(ValueError):
                    trusted.require_root_file(link)

    def test_snapshot_selection(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / ("a" * 64)
            snapshot.mkdir()
            data = b"trusted worker"
            (snapshot / "pib-build-worker").write_bytes(data)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"files": [{
                "path": "recipe/pib-build-worker",
                "sha256": hashlib.sha256(data).hexdigest()}]}), encoding="utf-8")
            with patch.object(trusted, "ROOT", root), patch.object(trusted, "require_root_directory"), \
                 patch.object(trusted, "require_root_file"):
                import contextlib
                import io
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    trusted.select(manifest)
                self.assertEqual(output.getvalue().strip(), str(snapshot))
                (snapshot / "pib-build-worker").write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    trusted.select(manifest)


@unittest.skipUnless(os.name == "posix", "cache requires Linux flock")
class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cache = cache_module.Cache(self.root / "cache")
        self.data = b"downloaded object" * 1000
        self.key = hashlib.sha256(self.data).hexdigest()
        self.requests = []
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                offset = int(self.headers.get("Range", "bytes=0-")[6:-1])
                owner.requests.append(offset)
                self.send_response(206 if offset else 200)
                if offset:
                    self.send_header("Content-Range", f"bytes {offset}-{len(owner.data)-1}/{len(owner.data)}")
                self.end_headers()
                self.wfile.write(owner.data[offset:])

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/object"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def fetch(self, name):
        return self.cache.fetch(self.url, self.key, self.root / name,
                                len(self.data), allow_http=True)

    def test_verified_copy_preserves_destination_on_failure(self):
        from unittest.mock import patch
        source = self.root / "source"
        source.write_bytes(self.data)
        self.cache.put(self.key, source)
        target = self.root / "target"
        target.write_bytes(b"previous")
        # A cache hit must not perform a separate digest pass.
        with patch.object(cache_module, "digest", side_effect=AssertionError("extra read")):
            self.assertTrue(self.cache.get(self.key, target, len(self.data)))
            self.assertTrue(self.fetch("fetched"))
        self.assertEqual(target.read_bytes(), self.data)
        target.write_bytes(b"previous")
        (self.cache.objects / self.key).write_bytes(b"corrupt")
        self.assertFalse(self.cache.get(self.key, target, len(self.data)))
        self.assertEqual(target.read_bytes(), b"previous")
        self.assertFalse(self.cache.get(self.key, target))
        self.assertEqual(target.read_bytes(), b"previous")
    @unittest.skipUnless(__import__("shutil").which("xz"), "requires xz")
    def test_decoded_cache_lifecycle(self):
        import lzma
        from unittest.mock import patch
        archive = self.root / "base.xz"
        archive.write_bytes(lzma.compress(self.data))
        target = self.root / "first.img"
        self.cache.materialize_decoded(archive, self.key, len(self.data), target)
        self.assertEqual(target.read_bytes(), self.data)
        target.write_bytes(b"modified")
        cached = self.cache.decoded_directory() / (self.key + ".img")
        self.assertEqual(cached.read_bytes(), self.data)
        with patch.object(cache_module.subprocess, "Popen", side_effect=AssertionError("unexpected decode")):
            self.cache.materialize_decoded(archive, self.key, len(self.data), self.root / "second.img")
        self.assertEqual((self.root / "second.img").read_bytes(), self.data)
        cached.write_bytes(b"x" * len(self.data))
        self.cache.materialize_decoded(archive, self.key, len(self.data), self.root / "repaired.img")
        self.assertEqual(cached.read_bytes(), self.data)
        with self.cache.lock(self.cache.decoded_lock(self.key)):
            self.cache.prune(clear=True, apply=True)
            self.assertTrue(cached.exists())
        self.cache.prune(clear=True, apply=True)
        self.assertFalse(cached.exists())
        self.assertEqual((self.root / "second.img").read_bytes(), self.data)

    def test_decoded_clone_and_copy_fallback(self):
        import errno
        from unittest.mock import patch
        source = self.root / "source.img"
        source.write_bytes(self.data)
        def clone(out_fd, operation, in_fd):
            while True:
                data = os.read(in_fd, 1024)
                if not data:
                    return 0
                os.write(out_fd, data)
        with patch("fcntl.ioctl", side_effect=clone):
            self.assertEqual(self.cache.clone_decoded(source, self.root / "clone", self.key, len(self.data)), "reflink")
        with patch("fcntl.ioctl", side_effect=OSError(errno.EOPNOTSUPP, "unsupported")):
            self.assertEqual(self.cache.clone_decoded(source, self.root / "copy", self.key, len(self.data)), "copy")
        for name in ("clone", "copy"):
            path = self.root / name
            self.assertEqual(path.read_bytes(), self.data)
            self.assertNotEqual(path.stat().st_ino, source.stat().st_ino)
            path.write_bytes(b"changed")
            self.assertEqual(source.read_bytes(), self.data)

    @unittest.skipUnless(__import__("shutil").which("xz"), "requires xz")
    def test_decoded_cache_rejects_bad_input(self):
        import lzma
        archive = self.root / "base.xz"
        archive.write_bytes(lzma.compress(self.data))
        target = self.root / "bad.img"
        for key, size in (("0" * 64, len(self.data)), (self.key, len(self.data) - 1),
                          (self.key, len(self.data) + 1)):
            with self.assertRaises(ValueError):
                self.cache.materialize_decoded(archive, key, size, target)
            self.assertFalse(target.exists())
        archive.write_bytes(b"truncated")
        with self.assertRaises(ValueError):
            self.cache.materialize_decoded(archive, self.key, len(self.data), target)
        self.assertFalse(target.exists())
        self.assertFalse(list(self.cache.decoded_directory().glob("*.img")))

    def test_concurrent_fetch_and_corruption(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            hits = list(pool.map(self.fetch, ["a", "b", "c", "d"]))
        self.assertEqual(hits.count(False), 1)
        self.assertEqual(self.requests, [0])
        (self.cache.objects / self.key).write_bytes(b"corrupt")
        self.assertFalse(self.fetch("e"))
        self.assertEqual((self.root / "e").read_bytes(), self.data)

    def test_resume_and_digest_failure(self):
        (self.cache.partial / self.key).write_bytes(self.data[:19])
        self.assertFalse(self.fetch("a"))
        self.assertEqual(self.requests, [19])
        with self.assertRaises(ValueError):
            self.cache.fetch(self.url, "0" * 64, self.root / "bad", len(self.data), allow_http=True)
        self.assertFalse((self.root / "bad").exists())

    def test_read_only_cache_commands_do_not_create_files(self):
        import contextlib
        import io
        from unittest.mock import patch
        missing = self.root / "missing"
        for action in (["inspect"], ["clear"], ["prune", "--max-size-bytes", "0"]):
            with patch("sys.argv", ["cache", "--root", str(missing), *action]), contextlib.redirect_stdout(io.StringIO()):
                cache_module.main()
            self.assertFalse(missing.exists())
        unknown = self.cache.objects / self.key
        unknown.write_bytes(self.data)
        cache_module.atomic_json(self.cache.metadata / (self.key + ".json"), {"last_used_at": 1})
        before = sorted(str(p.relative_to(self.cache.root)) for p in self.cache.root.rglob("*"))
        with patch("sys.argv", ["cache", "--root", str(self.cache.root), "clear"]), contextlib.redirect_stdout(io.StringIO()):
            cache_module.main()
        after = sorted(str(p.relative_to(self.cache.root)) for p in self.cache.root.rglob("*"))
        self.assertEqual(before, after)
        self.assertTrue(unknown.exists())

    def test_space_pruning_uses_available_bytes_and_lru(self):
        import contextlib
        import io
        from unittest.mock import patch
        self.fetch("first")
        other = self.root / "other"
        other.write_bytes(b"other object")
        key = hashlib.sha256(other.read_bytes()).hexdigest()
        self.cache.put(key, other)
        for k, used in ((self.key, 1), (key, 2)):
            cache_module.atomic_json(self.cache.metadata / (k + ".json"), {"last_used_at": used})
        with patch.object(cache_module, "available_bytes", return_value=0), contextlib.redirect_stdout(io.StringIO()) as output:
            self.cache.prune(target_free=1)
        self.assertIn("WOULD_DELETE object " + self.key, output.getvalue())
        self.assertNotIn("WOULD_DELETE object " + key, output.getvalue())
        self.assertTrue((self.cache.objects / self.key).exists())

    def test_prune_dry_run_busy_and_links(self):
        self.fetch("a")
        obj = self.cache.objects / self.key
        os.link(obj, self.root / "linked")
        with self.cache.lock(self.key):
            self.cache.prune(clear=True, apply=True)
        self.assertTrue(obj.exists())
        self.cache.prune(clear=True)
        self.assertTrue(obj.exists())
        self.cache.prune(clear=True, apply=True)
        self.assertFalse(obj.exists())
        self.assertEqual((self.root / "linked").read_bytes(), self.data)
        self.assertEqual((self.root / "a").read_bytes(), self.data)

    def test_offline_prepared_run_fork_after_eviction(self):
        import shutil
        import subprocess
        stage = self.root / "stage"
        recipe = stage / "recipe"
        shutil.copytree(ROOT / "recipe", recipe, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        runs = stage / "runs"
        source_id = "20261210T100001Z-v0.7.20-1235"
        source = runs / source_id
        for directory in ("inputs", "sources", "cache", "home"):
            (source / directory).mkdir(parents=True)
        stage_lock = stage / ".recipe-stage.lock"
        stage_lock.touch()
        build_lock = self.root / "build.lock"
        build_lock.touch()

        # Redirect only host identity checks and paths into the fixture.
        for name in ("pib-fork-prepared-run", "pib-finalize-inputs", "pib-validate-build-lock"):
            path = recipe / name
            script = path.read_text(encoding="utf-8").replace("/home/pib/pib-image-stage", str(stage))
            script = script.replace('[[ "$EUID" -ne 0 ]]', 'true')
            script = script.replace("/run/lock/pib-image-build.lock", str(build_lock))
            path.write_text(script, encoding="utf-8")
        tools = self.root / "bin"
        tools.mkdir()
        for name, body in (("findmnt", "#!/bin/sh\necho /dev/nvme0n1p2\n"),
                           ("tmux", "#!/bin/sh\nexit 0\n")):
            path = tools / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)
        env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"])
        env.pop("PIB_IMAGE_CLEANUP_UNPUBLISHED_CANDIDATE_RUN_IDS", None)

        def run(*args):
            result = subprocess.run(["bash", *map(str, args)], env=env, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual(result.returncode, 0, result.stdout)
            return result.stdout

        fixture = source / "fixture"
        fixture.write_bytes(self.data)
        self.cache.put(self.key, fixture)
        image = source / "inputs/base.img"
        self.assertTrue(self.cache.get(self.key, image))
        fixture.unlink()
        for name in ("inputs/containers.tar", "inputs/oci-manifest.tsv", "inputs/payload.tar",
                     "base-os.json", "asset-manifest.json", "ollama.json", "payload.json"):
            (source / name).write_bytes(name.encode())
        def sha(name):
            return hashlib.sha256((source / name).read_bytes()).hexdigest()

        lock = {
            "schema_version": 1, "state": "payload-prepared", "run_id": source_id,
            "software_version": "v0.7.20", "created_at": "2026-12-10T10:00:01Z",
            "smart_chats": "disabled", "variants": ["pib5edu"],
            "sources": {"pib-backend": {"commit": "a" * 40}, "cerebra": {"commit": "b" * 40}},
            "base_os": {"image_path": "inputs/base.img", "image_sha256": sha("inputs/base.img"),
                        "image_size_bytes": len(self.data), "manifest_path": "base-os.json",
                        "manifest_sha256": sha("base-os.json")},
            "containers": {"archive_path": "inputs/containers.tar", "archive_sha256": sha("inputs/containers.tar"),
                           "archive_bytes": (source / "inputs/containers.tar").stat().st_size,
                           "manifest_path": "inputs/oci-manifest.tsv", "manifest_sha256": sha("inputs/oci-manifest.tsv")},
            "assets": {"manifest_path": "asset-manifest.json", "manifest_sha256": sha("asset-manifest.json")},
            "ollama": {"manifest_path": "ollama.json", "manifest_sha256": sha("ollama.json")},
            "payload": {"archive_path": "inputs/payload.tar", "archive_sha256": sha("inputs/payload.tar"),
                        "archive_size_bytes": (source / "inputs/payload.tar").stat().st_size,
                        "manifest_path": "payload.json", "manifest_sha256": sha("payload.json")},
        }
        lock_file = source / "build-lock.json"
        lock_file.write_text(json.dumps(lock), encoding="utf-8")
        (source / "build-lock.json.sha256").write_text(
            hashlib.sha256(lock_file.read_bytes()).hexdigest() + "  build-lock.json\n", encoding="ascii")
        run(recipe / "pib-finalize-inputs", lock_file)
        self.cache.prune(clear=True, apply=True)
        self.assertFalse((self.cache.objects / self.key).exists())
        original_lock = lock_file.read_bytes()
        run(recipe / "pib-fork-prepared-run", "--worker", "--from", source_id)
        forked = [p for p in runs.iterdir() if p != source]
        self.assertEqual(len(forked), 1)
        fork = forked[0]
        self.assertEqual((fork / "inputs/base.img").read_bytes(), self.data)
        self.assertTrue(os.path.samefile(image, fork / "inputs/base.img"))
        self.assertEqual(lock_file.read_bytes(), original_lock)
        run(recipe / "pib-validate-build-lock", fork / "build-lock.json")

    def test_model_prefetch_and_legacy_import(self):
        import sys
        from unittest.mock import patch
        backend = self.root / "backend"
        scripts = backend / "setup/installation_scripts"
        scripts.mkdir(parents=True)
        (backend / "voice").mkdir()
        legacy = self.root / "legacy"
        legacy.mkdir()
        data = {"whisper": b"whisper weights", "supertone": b"supertone weights"}
        for model, content in data.items():
            key = hashlib.sha256(content).hexdigest()
            filename = "model.bin" if model == "whisper" else "onnx/vocoder.onnx"
            (backend / "voice" / (model + "-model.yaml")).write_text("fixture", encoding="utf-8")
            module = (f"def load_config(root): return {{'model_size': 'small'}}\n"
                      f"def pinned_files(config): return {{{filename!r}: {{'sha256': {key!r}, 'size': {len(content)}}}}}\n"
                      "def download_url(config, name): return 'https://example.test/' + name\n")
            (scripts / ("provision_" + model + "_model.py")).write_text(module, encoding="utf-8")
            if model == "whisper":
                (legacy / key).write_bytes(content)
            (self.root / key).write_bytes(content)
        calls = []

        def fetch(cache, url, key, destination, size):
            hit = cache.get(key, destination, size)
            calls.append(hit)
            if not hit:
                cache.put(key, self.root / key, size)
                self.assertTrue(cache.get(key, destination, size))
            return hit

        destination = self.root / "models"
        argv = ["prefetch", "--cache-root", str(self.cache.root), "--backend", str(backend),
                "--destination", str(destination), "--legacy-whisper-cache", str(legacy)]
        with patch.dict(sys.modules, {"pib_download_cache": cache_module}), \
             patch.object(sys, "path", list(sys.path)), patch.object(sys, "argv", argv), \
             patch.object(cache_module.Cache, "fetch", fetch):
            prefetch = load("prefetch_fixture", ROOT / "recipe/pib-prefetch-models.py")
            prefetch.main()
            prefetch.main()
        self.assertEqual(calls, [True, False])
        self.assertEqual((destination / "whisper/small/model.bin").read_bytes(), data["whisper"])
        self.assertEqual((destination / "supertone/onnx/vocoder.onnx").read_bytes(), data["supertone"])

    def test_image_partial_resume(self):
        import io
        import lzma
        from unittest.mock import patch
        image = b"official image" * 1000
        identity = hashlib.sha256(image).hexdigest()
        archive = lzma.compress(image)
        requests = []

        class Response(io.BytesIO):
            def __init__(self, data, offset, interrupted=False):
                super().__init__(data)
                self.status = 206 if offset else 200
                self.headers = {"Content-Range": f"bytes {offset}-{len(archive)-1}/{len(archive)}"} if offset else {}
                self.interrupted = interrupted

            def geturl(self):
                return "https://example.test/image.xz"

            def read(self, size=-1):
                if self.interrupted and self.tell():
                    raise OSError("connection interrupted")
                return super().read(19 if self.interrupted else size)

        def open_response(request, **_):
            header = request.get_header("Range")
            offset = int(header[6:-1]) if header else 0
            requests.append(offset)
            return Response(archive[offset:], offset, interrupted=len(requests) == 1)

        with patch.object(cache_module.urllib.request, "urlopen", side_effect=open_response):
            with self.assertRaises(OSError):
                self.cache.fetch_image("https://example.test/image.xz", identity, len(image), self.root / "first", len(archive))
            self.cache.fetch_image("https://example.test/image.xz", identity, len(image), self.root / "second", len(archive))
        self.assertEqual(requests, [0, 19])
        self.assertEqual((self.root / "second").read_bytes(), archive)

    def test_image_identity_reuse(self):
        import io
        import lzma
        from unittest.mock import patch
        image = b"official image" * 1000
        identity = hashlib.sha256(image).hexdigest()
        archive = lzma.compress(image)

        class Response(io.BytesIO):
            def geturl(self):
                return "https://example.test/image.xz"

        with patch.object(cache_module.urllib.request, "urlopen", side_effect=lambda *a, **k: Response(archive)) as request:
            self.cache.fetch_image("https://example.test/image.xz", identity, len(image), self.root / "first", len(archive))
            self.cache.fetch_image("https://example.test/other-url", identity, len(image), self.root / "second", len(archive))
            self.assertEqual(request.call_count, 1)
        self.assertEqual((self.root / "second").read_bytes(), archive)
        with patch.object(cache_module.urllib.request, "urlopen", side_effect=lambda *a, **k: Response(archive)):
            with self.assertRaises(ValueError):
                self.cache.fetch_image("https://example.test/bad", "0" * 64, len(image), self.root / "bad")
        self.assertFalse((self.root / "bad").exists())

    def test_import_materialize_and_alias(self):
        source = self.root / "source"
        source.write_bytes(self.data)
        self.cache.put(self.key, source, len(self.data), "fixture")
        identity = hashlib.sha256(b"image identity").hexdigest()
        self.cache.alias_put(identity, self.key)
        target = self.root / "materialized"
        self.assertTrue(self.cache.alias_get(identity, target))
        self.assertEqual(target.read_bytes(), self.data)
        self.cache.prune(clear=True, apply=True)
        self.assertFalse(self.cache.alias_get(identity, target))
        self.assertEqual(target.read_bytes(), self.data)
        with self.assertRaises(ValueError):
            self.cache.put("0" * 64, source)

    def test_tree_pruning_and_symlinks(self):
        key = hashlib.sha256(b"tree").hexdigest()
        tree = self.cache.trees / key
        tree.mkdir()
        (tree / "model").write_bytes(b"model")
        cache_module.atomic_json(self.cache.tree_metadata / (key + ".json"), {"last_used_at": 1})
        with self.cache.lock(key):
            self.cache.prune(older_than=1, apply=True)
        self.assertTrue(tree.exists())
        self.cache.prune(max_size=0, apply=True)
        self.assertFalse(tree.exists())
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "keep").write_text("safe")
        (self.cache.trees / key).symlink_to(outside, target_is_directory=True)
        cache_module.atomic_json(self.cache.tree_metadata / (key + ".json"), {"last_used_at": 1})
        self.cache.prune(clear=True, apply=True)
        self.assertTrue((outside / "keep").exists())

    def test_image_partial_cleanup(self):
        identity = "a" * 64
        directory = self.cache.partial / ("image-" + identity + "-fixture")
        directory.mkdir()
        (directory / "image.xz").write_bytes(b"partial")
        os.utime(directory / "image.xz", (1, 1))
        os.utime(directory, (1, 1))
        lock_key = hashlib.sha256(("image:" + identity).encode()).hexdigest()
        with self.cache.lock(lock_key):
            self.cache.prune_partials(1, apply=True)
        self.assertTrue(directory.exists())
        self.cache.prune_partials(1)
        self.assertTrue(directory.exists())
        self.cache.prune_partials(1, apply=True)
        self.assertFalse(directory.exists())

    def test_partial_cleanup(self):
        with self.cache.lock(self.key):
            pass
        partial = self.cache.partial / self.key
        partial.write_bytes(b"old")
        os.utime(partial, (1, 1))
        self.cache.prune_partials(1)
        self.assertTrue(partial.exists())
        with self.cache.lock(self.key):
            self.cache.prune_partials(1, apply=True)
        self.assertTrue(partial.exists())
        self.cache.prune_partials(1, apply=True)
        self.assertFalse(partial.exists())


def load_tests(loader, tests, pattern):
    """Include the focused stream and acquisition fixtures in the canonical suite."""
    stream_tests = load("stream_tests", ROOT / "tests/test-stream-hash.py")
    tests.addTests(loader.loadTestsFromModule(stream_tests))
    return tests


if __name__ == "__main__":
    unittest.main()
