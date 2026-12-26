"""Reads somebody's repository without changing it: what it is written in, how it is tested, what matters in it.

Everything comes from the last commit, because that is what a build starts from.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from fnmatch import fnmatch
from itertools import count
from pathlib import Path, PurePosixPath

from crucible.contracts import RepoProfile, WorkshopError
from crucible.engine.exports import slugify

from .toolchain import LOCK_FILES, NODE_TEST, PYTEST, PYTHON, git, git_bytes

LANGUAGES = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".rs": "rust", ".go": "go", ".java": "java", ".kt": "kotlin",
    ".rb": "ruby", ".php": "php", ".cs": "c#", ".c": "c", ".h": "c", ".cpp": "c++", ".swift": "swift",
}  # fmt: skip
_VENDORED = {".git", "node_modules", ".venv", "venv", "target", "dist", "build", "vendor", "__pycache__"}
_PRIVATE = (
    ".env*", "*.env", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa*", "id_ed25519*", ".npmrc",
    ".pypirc", ".netrc", ".htpasswd", "credentials", "credentials.*", "secret.*", "secrets.*", "*.tfvars", "*.tfstate",
)  # fmt: skip
_MANIFESTS = {
    "python": ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "pytest.ini", "tox.ini"),
    "node": ("package.json",),
    "rust": ("Cargo.toml",),
    "go": ("go.mod",),
}
_ENTRY = re.compile(r"(^|/)(__main__|main|app|cli|index|server|lib|manage)\.\w+$")
IS_TEST = re.compile(r"(^|/)(test_[^/]*|[^/]*_test|[^/]*\.(test|spec)|conftest)\.\w+$|(^|/)(tests?|__tests__)/")
_OUTLINE = re.compile(
    r"^\s*(export\s|pub\s|(async\s+)?def\s|class\s|(async\s+)?function\s|func\s|fn\s|type\s|interface\s|struct\s|enum\s|trait\s|impl\b)"
)
_MAX_FILE = 100_000


@dataclass
class Source:
    """What the architect gets to read."""

    files: dict[str, str] = field(default_factory=dict)  # whole, the most relevant first
    outline: str = ""  # only the declarations of what did not fit


async def read_repo(path: Path, *, title: str, branch: str | None = None) -> tuple[RepoProfile, list[str]]:
    """The profile, and one sentence for each thing that had to be assumed. WorkshopError says what is wrong."""
    if not path.is_dir():  # noqa: ASYNC240
        raise WorkshopError(f"The folder {path} does not exist.")
    root = await _find_root(path)
    files = [name for name, _, _ in await _list_files(root)]
    current = await git(root, "symbolic-ref", "-q", "--short", "HEAD", ok=(0, 1))
    status = await git_bytes(root, "status", "--porcelain", "-z", "--no-renames")
    changed = [line[3:] for line in status.decode("utf-8", errors="replace").split("\0") if line]
    commands, notes = await _commands(root, files)
    profile = RepoProfile(
        root_path=root.as_posix(),
        is_existing_repo=True,
        base_branch=current or await git(root, "rev-parse", "HEAD"),
        integration_branch=await _branch(root, title, branch),
        file_tree_summary=_tree(files),
        key_files=_key_files(files),
        uncommitted_files=sum(not name.startswith(".crucible_") for name in changed),
        **commands,
    )
    return profile, notes


async def read_source(root: Path, wanted: str, limit: int = 60_000) -> Source:
    """Source worth reading before planning `wanted`, never more than about `limit` characters."""
    listed = [
        (name, sha) for name, size, sha in await _list_files(root)
        if size <= _MAX_FILE and not is_private(name) and _is_text(name)
    ]  # fmt: skip
    # shortcut: only the first 1500 readable files are searched, rank by an index if repositories get bigger
    texts = await _read(root, sorted(listed, key=lambda f: (f[0].count("/"), f[0]))[:1500])
    words = {word for word in re.findall(r"[a-z]{4,}", wanted.lower())} - {"with", "that", "this", "from", "when"}

    def worth(name: str) -> float:
        path, text = name.lower(), texts[name].lower()
        score = sum(6 * (w in path) + min(text.count(w), 5) for w in words)
        score += 20 * bool(re.match(r"readme", path)) + 15 * (path in _flat_manifests()) + 8 * bool(_ENTRY.search(path))
        return score - name.count("/") - 4 * bool(IS_TEST.search(name))

    source, room = Source(), limit * 3 // 4
    names = sorted(texts, key=worth, reverse=True)
    for name in names:
        text = texts[name] if len(texts[name]) <= 12_000 else texts[name][:12_000] + "\n[cut here]\n"
        if len(text) <= room and text.strip():
            source.files[name] = text
            room -= len(text)
    lines, room = [], limit // 4
    for name in names:
        found = [line.rstrip()[:160] for line in texts[name].splitlines() if _OUTLINE.match(line)][:40]
        if name in source.files or not found:
            continue
        block = "\n".join([f"{name}:", *(f"  {line}" for line in found)])
        if len(block) > room:
            break
        lines.append(block)
        room -= len(block) + 1
    source.outline = "\n".join(lines)
    return source


def is_private(name: str) -> bool:
    """Whether this file must not be shown to a model by us."""
    base = PurePosixPath(name).name.lower()
    return base in LOCK_FILES or any(fnmatch(base, pattern) for pattern in _PRIVATE)


# ---------------------------------------------------------------- git


async def _find_root(path: Path) -> Path:
    try:
        if await git(path, "rev-parse", "--is-bare-repository") == "true":
            raise WorkshopError(f"{path} is a bare repository, without files to work on. Use a normal clone of it.")
        root = Path(await git(path, "rev-parse", "--show-toplevel"))
    except WorkshopError as error:
        if "not a git repository" in str(error):
            raise WorkshopError(f"{path} is not a git repository. Run `git init` and commit your files first.") from None
        raise
    if not await git(root, "rev-parse", "-q", "--verify", "HEAD", ok=(0, 1)):
        raise WorkshopError(f"The repository {root} has no commits yet. Commit your files first.")
    return root


async def _branch(root: Path, title: str, wanted: str | None) -> str:
    async def exists(name: str) -> bool:
        return bool(await git(root, "rev-parse", "-q", "--verify", f"refs/heads/{name}", ok=(0, 1)))

    if wanted:
        try:
            await git(root, "check-ref-format", "--branch", wanted)
        except WorkshopError:
            raise WorkshopError(f"{wanted!r} is not a valid branch name.") from None
        if await exists(wanted):
            raise WorkshopError(f"The branch {wanted} already exists. Choose another name with --branch.")
        return wanted
    base = f"crucible/{slugify(title)}"
    for n in count(1):
        name = base if n == 1 else f"{base}-{n}"
        if not await exists(name):
            return name
    raise AssertionError("unreachable")


async def _list_files(root: Path) -> list[tuple[str, int, str]]:
    """(path, size, blob) of every file in the last commit that is not somebody else's code."""
    out = []
    for entry in (await git_bytes(root, "ls-tree", "-r", "-l", "-z", "HEAD")).decode("utf-8", errors="replace").split("\0"):
        meta, _, name = entry.partition("\t")
        if name and meta.split()[1] == "blob" and not _VENDORED & set(name.split("/")[:-1]):
            _, _, sha, size = meta.split()
            out.append((name, int(size), sha))
    return out


async def _read(root: Path, files: list[tuple[str, str]]) -> dict[str, str]:
    """Contents from the last commit, leaving out what turns out to be binary."""
    if not files:
        return {}
    data = await git_bytes(root, "cat-file", "--batch", stdin="".join(f"{sha}\n" for _, sha in files).encode())
    texts, at = {}, 0
    for name, _ in files:
        end = data.index(b"\n", at)
        size = int(data[at:end].split()[2])
        blob = data[end + 1 : end + 1 + size]
        at = end + 1 + size + 1
        if b"\0" not in blob:
            texts[name] = blob.decode("utf-8", errors="replace")
    return texts


# ---------------------------------------------------------------- what kind of project


async def _commands(root: Path, files: list[str]) -> tuple[dict, list[str]]:
    """The fields of RepoProfile that say how to work here, and what was assumed."""
    languages = Counter(lang for f in files if (lang := LANGUAGES.get(PurePosixPath(f).suffix.lower())))
    present = {kind: sum(n for lang, n in languages.items() if _kind(lang) == kind) for kind in _MANIFESTS}
    managed = [kind for kind, names in _MANIFESTS.items() if any(name in files for name in names)]
    kind = max(managed or present, key=lambda k: present[k])
    texts = await _root_texts(root, files)
    commands, notes = {"python": _python, "node": _node, "rust": _rust, "go": _go}[kind](files, texts)
    own = [lang for lang, _ in languages.most_common() if _kind(lang) == kind]
    commands["primary_language"] = own[0] if own else kind
    if not managed and languages and _kind(top := languages.most_common(1)[0][0]) not in _MANIFESTS:
        commands["primary_language"] = top
    return commands, notes


def _kind(language: str) -> str:
    return "node" if language in ("javascript", "typescript") else language


async def _root_texts(root: Path, files: list[str]) -> dict[str, str]:
    wanted = {*_flat_manifests(), "uv.lock"}
    listed = [(name, sha) for name, _, sha in await _list_files(root) if name in wanted or name.startswith("requirements")]
    return await _read(root, listed)


def _flat_manifests() -> set[str]:
    return {name for names in _MANIFESTS.values() for name in names}


def _python(files: list[str], texts: dict[str, str]) -> tuple[dict, list[str]]:
    try:
        project = tomllib.loads(texts.get("pyproject.toml", ""))
    except tomllib.TOMLDecodeError as error:
        raise WorkshopError(f"pyproject.toml cannot be read: {error}") from error
    tests = [f for f in files if re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", f)]
    notes = [] if tests else ["No tests were found in this repository, so pytest is assumed."]
    paths = project.get("tool", {}).get("pytest", {}).get("ini_options", {}).get("testpaths")
    folder = ([paths] if isinstance(paths, str) else paths or [_common_folder(tests, "tests")])[0].strip("/")
    declared = "\n".join(text for name, text in texts.items() if name != "uv.lock")
    lint = [PYTHON, "-m", "ruff", "check", "."] if re.search(r"""(^|["'])ruff\b(?!\.)""", declared, re.M) else []
    return dict(
        stack="python",
        test_command=PYTEST,
        lint_command=lint,
        setup_command=_python_setup(project, files, texts),
        attack_glob=f"{folder}/test_gauntlet_*.py".removeprefix("./"),
    ), notes


def _python_setup(project: dict, files: list[str], texts: dict[str, str]) -> list[str]:
    extras = [e for e in project.get("project", {}).get("optional-dependencies", {}) if e in ("test", "tests", "testing", "dev")]
    add = ["uv", "pip", "install", "--python", ".venv"]
    if "uv.lock" in files:
        sync = ["uv", "sync", "--frozen", *(word for e in extras for word in ("--extra", e))]
        return sync if "pytest" in texts["uv.lock"] else _chain(sync, [*add, "pytest"])
    install = [*add, "pytest"]
    if "build-system" in project or "setup.py" in files:
        install += ["-e", f".[{','.join(extras)}]" if extras else "."]
    elif "project" in project:
        install += ["-r", "pyproject.toml", *(word for e in extras for word in ("--extra", e))]
    if "dev" in project.get("dependency-groups", {}):
        install += ["--group", "dev"]
    for name in files:
        if re.fullmatch(r"requirements([-_](dev|test|tests))?\.txt", name):
            install += ["-r", name]
    return _chain(["uv", "venv", "--allow-existing", ".venv"], install)


def _chain(*commands: list[str]) -> list[str]:
    """Several commands as one, without a shell. `uv sync` alone would leave a new lock file behind."""
    return ["uv", "run", "--no-project", "python", "-c", f"import subprocess\nfor c in {list(commands)!r}: subprocess.check_call(c)"]


def _node(files: list[str], texts: dict[str, str]) -> tuple[dict, list[str]]:
    try:
        package = json.loads(texts.get("package.json", "{}"))
    except json.JSONDecodeError as error:
        raise WorkshopError(f"package.json cannot be read: {error}") from error
    scripts = package.get("scripts") or {}
    manager, install = next(
        (
            command for lock, *command in (
                ("pnpm-lock.yaml", "pnpm", ["install", "--frozen-lockfile"]),
                ("yarn.lock", "yarn", ["install", "--frozen-lockfile"]),
                ("package-lock.json", "npm", ["ci"]),
            ) if lock in files
        ),
        ("npm", ["install", "--no-package-lock"]),
    )  # fmt: skip
    has_tests = "test" in scripts and "no test specified" not in scripts["test"]
    needs = package.get("dependencies") or package.get("devDependencies")
    tests = [f for f in files if IS_TEST.search(f) and _kind(LANGUAGES.get(PurePosixPath(f).suffix, "")) == "node"]
    named = re.search(r"\.(test|spec)\.\w+$", tests[0]) if tests else None
    ending = named[0] if named else PurePosixPath(tests[0]).suffix if tests else ".test.js"
    return dict(
        stack="node",
        test_command=[manager, "test"] if has_tests else NODE_TEST,
        lint_command=[manager, "run", "lint"] if "lint" in scripts else [],
        setup_command=[manager, *install] if needs else [],
        attack_glob=f"{_common_folder(tests, 'tests')}/gauntlet_*{ending}" if has_tests else "tests/gauntlet_*.test.js",
    ), [] if has_tests else ["No test command was found in package.json, so `node --test` is assumed."]


def _rust(files: list[str], texts: dict[str, str]) -> tuple[dict, list[str]]:
    return dict(
        stack="other", test_command=["cargo", "test"], lint_command=["cargo", "clippy", "--quiet"],
        attack_glob="tests/gauntlet_*.rs",
    ), []  # fmt: skip


def _go(files: list[str], texts: dict[str, str]) -> tuple[dict, list[str]]:
    return dict(
        stack="other", test_command=["go", "test", "./..."], lint_command=["go", "vet", "./..."],
        attack_glob="gauntlet/gauntlet_*_test.go",  # a folder of its own, so any package name works
    ), []  # fmt: skip


def _common_folder(files: list[str], default: str) -> str:
    folders = Counter(str(PurePosixPath(f).parent) for f in files)
    folder = min(folders, key=lambda f: (-folders[f], len(f))) if folders else default
    return default if folder == "." else folder


# ---------------------------------------------------------------- what is in it


def _tree(files: list[str]) -> str:
    """One line per folder."""
    folders: dict[str, list[str]] = {}
    for name in files:
        path = PurePosixPath(name)
        folders.setdefault(str(path.parent), []).append(path.name)
    lines = []
    for folder, names in sorted(folders.items(), key=lambda item: (item[0].count("/"), item[0]))[:120]:
        more = f" and {len(names) - 14} more" if len(names) > 14 else ""
        lines.append(f"{'' if folder == '.' else folder + '/'}: {', '.join(names[:14])}{more}".removeprefix(": "))
    if len(folders) > 120:
        lines.append(f"and {len(folders) - 120} more folders")
    return "\n".join(lines)


def _key_files(files: list[str]) -> list[str]:
    shallow = sorted(files, key=lambda f: (f.count("/"), f))
    readme = [f for f in shallow if re.match(r"readme", f, re.I)]
    manifests = [f for f in shallow if f in _flat_manifests()]
    entries = [f for f in shallow if _ENTRY.search(f) and PurePosixPath(f).suffix in LANGUAGES]
    return list(dict.fromkeys(readme[:1] + manifests + entries))[:12]


def _is_text(name: str) -> bool:
    suffix = PurePosixPath(name).suffix.lower()
    return suffix in LANGUAGES or suffix in (".md", ".toml", ".json", ".yaml", ".yml", ".cfg", ".ini", ".sql", ".html", ".css")
