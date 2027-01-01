"""Release versioning: every push to main gets the next version, unless only documents changed.

Each part counts 0-9 and rolls over into the part on its left:
1.0.1 → 1.0.2 … 1.0.9 → 1.1.0 … 1.9.9 → 2.0.0

  python packaging/version.py next          print the next version, from the git tags
  python packaging/version.py check         print "release: why" or "skip: why" for the current commit
  python packaging/version.py stamp X.Y.Z   write it into src/deluxechd/__init__.py (CI only)
"""
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INIT = os.path.join(ROOT, "src", "deluxechd", "__init__.py")
FIRST = (1, 0, 1)

# Documents never reach users inside a download, so changing only them doesn't need a release.
# LICENSE is not one: the Windows installer embeds it (LicenseFile in DeluxeCHD.iss).
DOC_EXTENSIONS = (".md", ".markdown")
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")
PACKAGED_DIRS = ("src/", "packaging/")  # everything here counts as shipped, whatever its type


def parse_tag(tag):
    m = re.fullmatch(r"v(\d+)\.(\d+)(?:\.(\d+))?", tag.strip())
    return (int(m[1]), int(m[2]), int(m[3] or 0)) if m else None


def bump(v):
    major, minor, patch = v
    patch += 1
    if patch > 9:
        patch, minor = 0, minor + 1
    if minor > 9:
        minor, major = 0, major + 1
    return major, minor, patch


def next_version(tags):
    released = [v for v in map(parse_tag, tags) if v]
    if not released:
        return FIRST
    return max(FIRST, bump(max(released)))


def git(*args, root=ROOT, ok=(0,)):
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, encoding="utf-8")
    if out.returncode not in ok:
        raise RuntimeError(f"git {args[0]} failed: {out.stderr.strip()}")
    return out.stdout


def git_tags(root=ROOT):
    return git("tag", "--list", "v*", root=root).split()


def is_document(path, tag, root=ROOT):
    """True for Markdown, and for images that the README shows and no other file mentions."""
    if path.startswith(PACKAGED_DIRS):
        return False
    if path.lower().endswith(DOC_EXTENSIONS):
        return True
    if not path.lower().endswith(IMAGE_EXTENSIONS):
        return False
    # Look at both sides, so removing an image along with its README link counts too
    for ref in (tag, "HEAD"):
        others = git("grep", "-lF", "-e", os.path.basename(path), ref, "--", ".", ":!*.md", ":!*.markdown",
                     root=root, ok=(0, 1))
        if others:
            return False
    return any(path in git("show", f"{ref}:README.md", root=root) for ref in (tag, "HEAD"))


def release_decision(root=ROOT):
    """(release?, reason). Compares with the latest release, not the previous commit, so a change whose
    release failed is still picked up by a later push. Any doubt means release."""
    try:
        tags = [t for t in git_tags(root) if parse_tag(t)]
        if not tags:
            return True, "there is no earlier release to compare with"
        tag = max(tags, key=parse_tag)
        # --no-renames lists both names of a moved file, so code renamed to .md still counts as code
        changed = git("diff", "--name-only", "--no-renames", "-z", f"refs/tags/{tag}", "HEAD", root=root)
        changed = [p for p in changed.split("\0") if p]
        if not changed:
            return False, f"nothing changed since {tag}"
        other = [p for p in changed if not is_document(p, f"refs/tags/{tag}", root)]
    except Exception as e:
        return True, f"couldn't compare with the latest release ({e!r})"
    if other:
        more = f" and {len(other) - 1} more" if len(other) > 1 else ""
        return True, f"{other[0]!r}{more} changed since {tag}"
    return False, f"only documents changed since {tag} ({len(changed)} file{'s' if len(changed) > 1 else ''})"


def stamp(version):
    with open(INIT, encoding="utf-8") as fh:
        text = fh.read()
    new, n = re.subn(r'^__version__ = ".*"$', f'__version__ = "{version}"', text, flags=re.M)
    if n != 1:
        sys.exit("couldn't find __version__ in " + INIT)
    with open(INIT, "w", encoding="utf-8") as fh:
        fh.write(new)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "next":
        print(".".join(map(str, next_version(git_tags()))))
    elif sys.argv[1:] == ["check"]:
        release, reason = release_decision()
        print(f"{'release' if release else 'skip'}: {reason}")
    elif len(sys.argv) == 3 and sys.argv[1] == "stamp":
        stamp(sys.argv[2])
    else:
        sys.exit(__doc__)
