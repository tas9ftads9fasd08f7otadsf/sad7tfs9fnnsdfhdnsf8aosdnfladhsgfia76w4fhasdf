import os
import subprocess
import tempfile
import unittest
import zipfile

from load import WORKERS
from stubs import Stubs

ROOT = os.path.dirname(WORKERS)
SCRIPT = os.path.join(ROOT, "workers", "lib", "planetiler.sh")
MAIN = "com.onthegomap.planetiler.Main"


def jar(path, java=None, key="Java-Version"):
    """A jar shaped like Planetiler's: a Java 8 Main-Class stub, the real Java in the manifest."""
    lines = ["Manifest-Version: 1.0", f"Main-Class: {MAIN}"] + ([f"{key}: {java}"] if java else [])
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "\r\n".join(lines) + "\r\n\r\n")
        z.writestr(MAIN.replace(".", "/") + ".class", b"\xca\xfe\xba\xbe\x00\x00\x00\x34")


class PlanetilerJava(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.jar = os.path.join(self.dir.name, "planetiler.jar")

    def tearDown(self):
        self.dir.cleanup()

    def run_with(self, runner, **env):
        version = f'openjdk version "{runner}.0.1" 2026-10-21\n'
        with Stubs(java=[{"match": "-version", "err": version}]) as s:
            full = {**os.environ, "JAR": self.jar, "PATH": s.dir + os.pathsep + os.environ["PATH"], **env}
            return subprocess.run(["bash", SCRIPT], capture_output=True, text=True, cwd=ROOT, env=full)

    def test_623_cached_jar_for_a_newer_java_fails_at_once(self):
        # 623: the guard passed Java 21 and every layer died in `java -jar` on Planetiler's Java 25 jar
        jar(self.jar, java=25)
        r = self.run_with(21, JAVA_MIN="21")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("built for Java 25, the runner has 21", r.stdout)

    def test_623_jar_for_the_runners_java_passes(self):
        jar(self.jar, java=25)
        r = self.run_with(25)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Planetiler built for Java 25 ✓", r.stdout)

    def test_623_build_jdk_spec_stands_in_for_java_version(self):
        jar(self.jar, java=26, key="Build-Jdk-Spec")
        r = self.run_with(25)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("built for Java 26, the runner has 25", r.stdout)

    def test_623_jar_naming_no_java_fails(self):
        jar(self.jar)
        r = self.run_with(25)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("names no Java-Version", r.stdout)

    def test_623_runner_below_java_min_fails_before_the_jar(self):
        jar(self.jar, java=25)
        r = self.run_with(21)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("Planetiler is built for Java 25, the runner has 21", r.stdout)


if __name__ == "__main__":
    unittest.main()
