"""Project the user files selected by GNU Stow without using the live target."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


# Keep the runner's command-line exclusions aligned with scripts/stow-select.
IGNORES = (
    r'(^|/)\.git(/|$)', r'(^|/)\.gitignore$', r'(^|/)\.gitattributes$',
    r'(^|/)\.gitmodules$', r'(^|/)\.gitkeep$', r'(^|/)\.stow-local-ignore$',
    r'(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.tox|\.nox)(/|$)',
    r'\.py[co]$', r'(^|/)\.DS_Store$', r'(^|/)Thumbs\.db$', r'~$', r'\.sw[opx]$',
    r'(^|/)\.#', r'(^|/)#.*#$',
)


def policy_state(path):
    """Record the package policy without following a symlink or blocking on a FIFO."""
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(entry.st_mode):
        raise ValueError('.stow-local-ignore must be a regular file')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as policy:
        if policy_identity(os.fstat(policy.fileno())) != policy_identity(entry):
            raise ValueError('.stow-local-ignore changed during inventory')
        digest = hashlib.sha256(policy.read()).hexdigest()
        if policy_identity(path.lstat()) != policy_identity(entry):
            raise ValueError('.stow-local-ignore changed during inventory')
    return (*policy_identity(entry), digest)


def policy_identity(entry):
    return entry.st_dev, entry.st_ino, entry.st_mode, entry.st_mtime_ns, entry.st_size


def unreadable_tree(error):
    raise ValueError('cannot enumerate the complete Stow projection') from error


def expected_paths(repo, package):
    """Return package-relative links and the identity and digest of its ignore policy."""
    if not re.fullmatch(r'[A-Za-z0-9._-]+', package) or package in {'.', '..'}:
        raise ValueError('invalid Stow package name')
    stow = shutil.which('stow')
    if not stow:
        raise ValueError('GNU Stow is required')
    package_link = repo / 'stow' / package
    source = repo / 'packages' / package / 'install'
    if not package_link.is_symlink() or os.readlink(package_link) != f'../packages/{package}/install':
        raise ValueError('invalid Stow package mapping')
    policy_path = source / '.stow-local-ignore'
    policy = policy_state(policy_path)
    with tempfile.TemporaryDirectory(prefix='runner-stow-projection-', dir='/tmp') as directory:
        scratch = Path(directory)
        projected = scratch / 'target'
        projected.mkdir()
        args = [stow, '--dir', str(package_link.parent), '--target', str(projected), '--no-folding']
        args += ['--ignore=' + pattern for pattern in IGNORES]
        args += ['--stow', '--', package]
        result = subprocess.run(args, cwd=scratch, env={'PATH': os.environ['PATH'], 'HOME': str(scratch)},
                                capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError('Stow projection failed; check the package tree and .stow-local-ignore')
        paths = set()
        for directory, dirs, names in os.walk(projected, followlinks=False, onerror=unreadable_tree):
            for name in dirs + names:
                path = Path(directory) / name
                if path.is_symlink():
                    rel = path.relative_to(projected).as_posix()
                    linked = Path(os.path.abspath(path.parent / os.readlink(path)))
                    if linked != package_link / rel:
                        raise ValueError('unexpected link in Stow projection')
                    paths.add(rel)
                elif not path.is_dir():
                    raise ValueError('unexpected file in Stow projection')
    if policy_state(policy_path) != policy:
        raise ValueError('Stow policy changed during projection')
    return paths, policy


def main():
    try:
        repo, package = sys.argv[1:]
        paths, _ = expected_paths(Path(repo), package)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'stow inventory: {error}', file=sys.stderr)
        return 1
    for path in sorted(paths):
        sys.stdout.buffer.write(os.fsencode(path) + b'\0')
    return 0


if __name__ == '__main__':
    sys.exit(main())
