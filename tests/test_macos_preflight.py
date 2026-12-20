"""Orchestration checks only: synthetic tools do NOT compile Apple code."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PIN = (ROOT / "scripts/ios-compiler-pin.txt").read_text().strip()


class PreflightOrchestration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.scripts = self.root / "scripts"
        self.scripts.mkdir()
        shutil.copy(ROOT / "scripts/preflight-macos.sh", self.scripts)
        shutil.copy(ROOT / "scripts/ios-compiler-pin.txt", self.scripts)
        self.tools = self.root / "bin"
        self.tools.mkdir()
        self.sdk = self.root / "SDK space"
        (self.sdk / "System/Library/Frameworks/UIKit.framework").mkdir(parents=True)
        (self.sdk / "SDKSettings.json").touch()
        (self.sdk / "System/Library/Frameworks/UIKit.framework/UIKit.tbd").touch()
        self.log = self.root / "calls"
        self.env = dict(os.environ, PATH=str(self.tools)+os.pathsep+os.environ["PATH"],
                        SDK=str(self.sdk), LOG=str(self.log), PIN=PIN,
                        FAKE_CC=str(self.tools/"clang"))
        self.tool("uname", 'echo "${FAKE_OS:-Darwin}"')
        self.tool("xcodebuild", 'echo xcodebuild >> "$LOG"')
        self.tool("xcrun", '''
case "$*" in
  "--sdk iphoneos --show-sdk-path") echo "$SDK";;
  "--sdk iphoneos --show-sdk-version") echo 18.2;;
  "--find clang") echo "$FAKE_CC";;
  "--sdk macosx clang "*) shift 3; exec "$FAKE_CC" "$@";;
  *) exit 88;;
esac''')
        self.tool("git", '''
echo "git $*" >> "$LOG"
case "$*" in
  *"init -q "*) mkdir -p "${@: -1}";;
  *"fetch --no-tags --depth=1 "*) [ "${@: -1}" = "$PIN" ];;
  *"rev-parse FETCH_HEAD") echo "${FETCHED_PIN:-$PIN}";;
  *"show $PIN:ioscc.h") echo "int ioscc_cc(int argc,const char **argv);";;
  *) exit 89;;
esac''')
        self.tool("clang", '''
echo "clang $*" >> "$LOG"
if [[ "${FAIL_PROJECT:-}" == 1 && "$*" == *project_driver.m* ]]; then exit 31; fi
while (( $# )); do
  if [[ "$1" == -o ]]; then
    printf '#!/usr/bin/env bash\\nprintf "ran %%s\\\\n" "$0" >> "$LOG"\\n' > "$2"
    chmod +x "$2"
    break
  fi
  shift
done''')
        # Stub the existing independent Apple archive/language checks. The
        # actual script still runs unchanged on macOS, not in this harness.
        (self.scripts/"test-project-macos.sh").write_text('echo archive-language-check >> "$LOG"\n')
        (self.scripts/"test-framework-macos.sh").write_text('echo dylib-link-check >> "$LOG"\n')

    def tearDown(self):
        self.temp.cleanup()

    def tool(self, name, body):
        path = self.tools/name
        path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n"+body+"\n")
        path.chmod(0o755)

    def run_script(self,*args,**env):
        return subprocess.run(["bash",str(self.scripts/"preflight-macos.sh"),*args],
                              env=dict(self.env,**env),capture_output=True,text=True)

    def test_standalone_pin_and_all_checks(self):
        r=self.run_script()
        self.assertEqual(r.returncode,0,r.stderr)
        log=self.log.read_text()
        self.assertIn("fetch --no-tags --depth=1 https://github.com/mezyqq/ios-compiler.git "+PIN,log)
        self.assertIn("show "+PIN+":ioscc.h",log)
        for part in ("sdk_driver.m","project_driver.m","archive-language-check","dylib-link-check","-fsyntax-only","rk_archive_write.c"):
            self.assertIn(part,log)
        self.assertIn("Embedded LLVM, IPA packaging and device launch were not tested",r.stdout)
        # Temp header/host executables must be cleaned.
        ran = [Path(line[4:]) for line in log.splitlines() if line.startswith("ran ")]
        self.assertEqual(len(ran),2,log)
        self.assertFalse(any(path.exists() for path in ran))

    def test_existing_checkout_does_not_fetch(self):
        r=self.run_script(str(self.root/"existing checkout"))
        self.assertEqual(r.returncode,0,r.stderr)
        log=self.log.read_text()
        self.assertNotIn("fetch --",log)
        self.assertIn("show "+PIN+":ioscc.h",log)

    def test_wrong_fetch_pin_refused(self):
        r=self.run_script(FETCHED_PIN="0"*40)
        self.assertNotEqual(r.returncode,0)
        self.assertNotIn("clang ",self.log.read_text())

    def test_wrong_platform_refused(self):
        r=self.run_script(FAKE_OS="Linux")
        self.assertEqual(r.returncode,2)
        self.assertFalse(self.log.exists())

    def test_incomplete_sdk_refused(self):
        (self.sdk/"SDKSettings.json").unlink()
        r=self.run_script()
        self.assertEqual(r.returncode,2)
        self.assertIn("Incomplete",r.stderr)
        self.assertFalse(self.log.exists())

    def test_failed_foundation_check_stops(self):
        r=self.run_script(FAIL_PROJECT="1")
        self.assertEqual(r.returncode,31,r.stderr)
        self.assertNotIn("archive-language-check",self.log.read_text())
        self.assertNotIn("preflight passed",r.stdout)

    def test_bootstrap_uses_shared_pin_and_checks_first(self):
        mac=(ROOT/"scripts/bootstrap-macos.sh").read_text()
        linux=(ROOT/"scripts/bootstrap-linux.sh").read_text()
        for source in (mac,linux):
            self.assertIn("ios-compiler-pin.txt",source)
        self.assertLess(mac.index("preflight-macos.sh"),mac.index("&& make SDK="))


if __name__=="__main__":
    unittest.main()
