"""Exercise publication locking with disposable files."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("imager", str(ROOT / "recipe/pib-image-http-server"))
spec = importlib.util.spec_from_loader(loader.name, loader)
imager = importlib.util.module_from_spec(spec)
loader.exec_module(imager)


@unittest.skipIf(os.name != "posix", "Linux file locking required")
class PublicationLockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.lock = Path(self.temp.name) / "build.lock"
        self.lock.touch(mode=0o660)
        self.lock.chmod(0o660)
        self.settings = patch.multiple(imager, BUILD_LOCK_FILE=self.lock,
                                       LOCK_UID=os.getuid(), LOCK_GID=os.getgid())
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def test_existing_lock(self):
        with imager.publication_lock():
            self.assertTrue(self.lock.exists())

    def test_missing_and_wrong_mode_are_refused(self):
        self.lock.chmod(0o666)
        with self.assertRaises(SystemExit), imager.publication_lock():
            pass
        self.lock.unlink()
        with self.assertRaises(SystemExit), imager.publication_lock():
            pass
        self.assertFalse(self.lock.exists())

    def test_symlink_and_wrong_group_are_refused(self):
        with patch.object(imager, "LOCK_GID", os.getgid() + 1):
            with self.assertRaises(SystemExit), imager.publication_lock():
                pass
        self.lock.unlink()
        target = self.lock.with_suffix(".target")
        target.touch()
        self.lock.symlink_to(target)
        with self.assertRaises(SystemExit), imager.publication_lock():
            pass

    def test_wrong_owner_and_replaced_inode_are_refused(self):
        with patch.object(imager, "LOCK_UID", os.getuid() + 1):
            with self.assertRaises(SystemExit), imager.publication_lock():
                pass
        def replace_lock(*args):
            replacement = self.lock.with_suffix(".new")
            replacement.touch(mode=0o660)
            replacement.chmod(0o660)
            os.replace(replacement, self.lock)
        with patch("fcntl.flock", side_effect=replace_lock):
            with self.assertRaises(SystemExit), imager.publication_lock():
                pass


if __name__ == "__main__":
    unittest.main()
