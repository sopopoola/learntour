"""Read a repository through git: commits, and files at any commit."""
import re
import subprocess
from pathlib import Path


class Git:
    def __init__(self, root):
        self.root = Path(root)
        self._shown = {}  # (commit, path) -> content; commits are immutable, so this is safe to cache
        self._prefix = None

    def run(self, *args, check=True):
        result = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if check and result.returncode:
            raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result

    def rev(self, rev="HEAD", short=False):
        out = self.run("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False).stdout.strip()
        return (out[:12] if short else out) or None

    @property
    def prefix(self):
        """Path of `root` inside the git repository, e.g. 'packages/api/'; '' at the top level."""
        if self._prefix is None:
            self._prefix = self.run("rev-parse", "--show-prefix", check=False).stdout.strip()
        return self._prefix

    def show(self, rev, path):
        key = (rev, path)
        if key in self._shown:
            return self._shown[key]
        result = self.run("show", f"{rev}:{self.prefix}{path}", check=False)
        content = result.stdout if result.returncode == 0 else None
        if re.fullmatch(r"[0-9a-f]{7,40}", rev):  # cache only immutable commit ids, not HEAD or branches
            self._shown[key] = content
        return content

    def renamed_to(self, rev, path, head="HEAD"):
        out = self.run("diff", "-M", "--name-status", rev, head, check=False).stdout
        for line in out.splitlines():
            parts = line.split("\t")
            if parts[0].startswith("R") and len(parts) == 3 and parts[1] == self.prefix + path:
                return parts[2][len(self.prefix):] if parts[2].startswith(self.prefix) else "/" + parts[2]
        return None

    def commits(self, start, end):
        out = self.run("rev-list", "--reverse", "--first-parent", f"{start}..{end}").stdout
        return out.split()

    def subject(self, rev):
        return self.run("log", "-1", "--format=%cs %s", rev).stdout.strip()


def find_root(start="."):
    """The top level of the git repository that contains `start`, or `start` itself outside git."""
    top = Git(start).run("rev-parse", "--show-toplevel", check=False).stdout.strip()
    return top or str(start)


class Reader:
    """Reads files from the working tree (rev=None) or from a commit."""

    def __init__(self, git, rev=None):
        self.git, self.rev = git, rev

    def read(self, path):
        if self.rev is None:
            p = self.git.root / path
            return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
        return self.git.show(self.rev, path)
