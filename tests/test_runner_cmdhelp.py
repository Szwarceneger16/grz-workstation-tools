import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ZSH = shutil.which("zsh")
ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "packages/zsh-tools/install/.zsh_scripts"


@unittest.skipUnless(ZSH, "zsh is required")
class CmdhelpTests(unittest.TestCase):
    def test_audit_and_completion_cover_both_user_bin_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            user_bin = home / ".local/bin"
            custom_bin = home / ".local/my-custom-bin"
            external_bin = home / "external"
            help_bin = home / ".zsh_scripts/cmdhelp/bin"

            for path in (user_bin, custom_bin, external_bin, help_bin):
                path.mkdir(parents=True)
            for path in (
                user_bin / "alpha", custom_bin / "beta", user_bin / "missing-manual",
                user_bin / "shadowed", external_bin / "shadowed",
                user_bin / "duplicate", custom_bin / "duplicate",
            ):
                path.touch(mode=0o700)
            for name in ("alpha", "beta", "duplicate", "guide-alone"):
                (help_bin / f"{name}.md").touch()

            env = dict(os.environ, HOME=directory, ZSH_TOOLS_ROOT=str(home / ".zsh_scripts"),
                       PATH=f"{external_bin}:{user_bin}:{custom_bin}:{os.defpath}")
            result = subprocess.run(
                [ZSH, "-fc", """
                    source "$1"
                    __cmdhelp_compute_audit_cache
                    print -r -- "active:$(__cmdhelp_active_bin_names | paste -sd,)"
                    print -r -- "help-only:${(j:,:)__CMDHELP_HELP_ONLY_BIN}"
                    print -r -- "missing-help:${(j:,:)__CMDHELP_MISSING_HELP_BIN}"
                    print -r -- "inactive:${(j:,:)__CMDHELP_INACTIVE_BIN}"
                    compadd() { print -r -- "topics:${(j:,:)topics}"; }
                    words=(cmdhelp '')
                    CURRENT=2
                    source "$2"
                """, "cmdhelp-test",
                 str(TOOLS / "core/11-cmdhelp.zsh"), str(TOOLS / "completion/functions/_cmdhelp")],
                env=env, text=True, capture_output=True, timeout=10, check=True,
            )

        fields = dict(line.split(":", 1) for line in result.stdout.splitlines())
        self.assertEqual(fields["active"], "alpha,beta,duplicate,missing-manual")
        self.assertEqual(fields["help-only"], "guide-alone")
        self.assertEqual(fields["missing-help"], "missing-manual")
        self.assertEqual(fields["inactive"], "shadowed")
        self.assertEqual(fields["topics"].split(",").count("duplicate"), 1)
        self.assertIn("missing-manual", fields["topics"].split(","))
        self.assertIn("beta", fields["topics"].split(","))


if __name__ == "__main__":
    unittest.main()
