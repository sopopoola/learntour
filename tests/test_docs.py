"""The documentation: its examples run and print what it says, and it covers every command and status."""
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import learntour as lt  # noqa: E402

DOCS = ROOT / "docs"
PAGES = [ROOT / "README.md", *sorted(DOCS.rglob("*.md"))]
BLOCK = re.compile(r"^```(\w*)([^\n]*)\n(.*?)^```$", re.M | re.S)
# What a reader types after a prompt of LearnTour, as shown in an example.
PROMPT = re.compile(r"^(  objective:|Level \(.*?\):|Tours to take first, .*?:) ?(.*)\n", re.M)


def blocks(page):
    return [(lang, info.strip(), body) for lang, info, body in BLOCK.findall(page.read_text(encoding="utf-8"))]


def commands(session):
    """[(command, what it prints)] of a console block: '$ ' starts a command, '> ' continues it."""
    found = []
    for line in session.splitlines(keepends=True):
        if line.startswith("$ "):
            found.append([line[2:], ""])
        elif line.startswith("> ") and not found[-1][1]:
            found[-1][0] += line[2:]
        else:
            found[-1][1] += line
    return found


def same_ids(text):
    return re.sub(r"\b[0-9a-f]{12}\b", "COMMIT", text).strip()


@pytest.mark.parametrize("page", ["first-tour", "recipes/upgrade-codetour"])
def test_examples_print_what_the_page_says(page, tmp_path):
    """Follow a page: create the files it shows (blocks with a title) and run its console blocks."""
    import pty
    import termios
    tools, work = tmp_path / "bin", tmp_path / "work"
    tools.mkdir()
    work.mkdir()
    (tools / "learntour").write_text(f'#!/bin/sh\nexec "{sys.executable}" -m learntour "$@"\n')
    (tools / "learntour").chmod(0o755)
    who = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
           for key, value in (("NAME", "T"), ("EMAIL", "t@example.com"))}
    env = {**os.environ, **who, "PYTHONPATH": str(ROOT / "src"), "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}
    ran = 0
    for lang, info, body in blocks(DOCS / f"{page}.md"):
        title = re.search(r'title="([^"]+)"', info)
        if title:
            (work / title.group(1)).parent.mkdir(parents=True, exist_ok=True)
            (work / title.group(1)).write_text(body)
        for command, expected in commands(body) if lang == "console" else []:
            keyboard, terminal = pty.openpty()  # LearnTour asks questions only in a terminal
            attributes = termios.tcgetattr(terminal)
            attributes[3] &= ~termios.ECHO
            termios.tcsetattr(terminal, termios.TCSANOW, attributes)
            os.write(keyboard, "".join(answer + "\n" for _, answer in PROMPT.findall(expected)).encode())
            result = subprocess.run(["bash", "-c", f'{command}\npwd > "{tmp_path}/cwd"'], cwd=work, env=env, text=True,
                                    stdin=terminal, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
            os.close(keyboard)
            os.close(terminal)
            work = Path((tmp_path / "cwd").read_text().strip())
            assert same_ids(result.stdout) == same_ids(PROMPT.sub(r"\1 ", expected)), command
            ran += 1
    assert ran


def test_documented_commands_are_valid(monkeypatch, capsys):
    """Every learntour command in the documentation has arguments that LearnTour accepts."""
    class Accepted(Exception):
        pass

    def accept(*_):
        raise Accepted

    monkeypatch.setattr("learntour.cli.Git", accept)
    monkeypatch.setattr("learntour.cli.explain_status", accept)
    checked = 0
    for page in PAGES:
        for lang, _, body in blocks(page):
            lines = [c for c, _ in commands(body)] if lang == "console" else body.replace("\\\n", " ").splitlines()
            for line in lines if lang in ("console", "sh", "") else []:
                if not line.startswith("learntour ") or "--version" in line:
                    continue
                try:
                    lt.main(shlex.split(line.replace("\\\n", " "), comments=True)[1:])
                except Accepted:
                    checked += 1
                except SystemExit:
                    pytest.fail(f"{page.name}: {line}\n{capsys.readouterr().err}")
    assert checked > 20


def test_commands_page_covers_every_command_and_option(capsys):
    def usage(*command):
        with pytest.raises(SystemExit):
            lt.main([*command, "--help"])
        return capsys.readouterr().out.split("\n\n")[0]

    text = (DOCS / "commands.md").read_text(encoding="utf-8")
    sections = {s.split("\n")[0].strip("` "): s for s in re.split(r"^## ", text, flags=re.M)}
    names = re.search(r"\{([a-z,-]+)\}", usage()).group(1).split(",")
    assert "check" in names
    for name in names:
        assert name in sections
        for option in re.findall(r"--[a-z][a-z-]*", usage(name)):
            assert f"`{option}" in sections[name], f"{name} {option}"


def test_statuses_page_covers_every_status():
    text = (DOCS / "statuses.md").read_text(encoding="utf-8")
    assert re.findall(r"^## `(\w+)`$", text, re.M) == list(lt.SEVERITY)


def test_site_has_every_page():
    config = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    in_menu = set(re.findall(r": ([\w/-]+\.md)$", config, re.M))
    assert in_menu == {p.relative_to(DOCS).as_posix() for p in DOCS.rglob("*.md")} - {"releasing.md"}
