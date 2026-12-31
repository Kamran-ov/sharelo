#!/usr/bin/env python3
"""Ticket 086: Claude Code's PreToolUse hook for Bash (.claude/settings.json).

A refused command used to stop a whole ticket, because a refusal does not say what to do instead.
This hook rejects the same commands earlier, with one sentence that does. The table is in
docs/testing.md "Command guard"; every deny rule of the settings must have its sentence here
(tests/test_bash_guard.py).

Exit 2 = rejected, the sentence is on stderr. Exit 0 without output = no opinion: the normal
permission check decides. It never approves anything. It is a help, not a security border: when
it cannot read a command it exits 1, and the call goes on to the normal check.
"""

import json
import os
import re
import sys
from pathlib import Path

WRITE = "Use the Write or Edit tool. This is not a refusal, carry on."
FOREGROUND = "Run it in the foreground, one command."
ONE_BY_ONE = (
    "Run each command on its own, without a loop or a wait. This is not a refusal, carry on."
)
SERVER = "This never ends: use make test or make e2e, which start and stop the servers."
LOG_ONCE = "Read the log once, without -f."
NO_FORCE = "Never force-push: fetch, bring the remote commits in, and push again."
NOT_PROTECTED = "Not from a session: push the ticket branch, the PR brings it to develop."
NO_MERGE = "Not from a session: the Author merges through the PR."
NO_SUDO = "Run it without sudo."
NO_WIPE = "Remove only the folder you mean, by its full path."

# Inside a word: a variable or a command substitution, resolved once the assignments are known.
REF = re.compile("\x01(.*?)\x02", re.S)


class Unreadable(Exception):
    """The command is not one this reader understands (an unclosed quote, for example)."""


class Command:
    """One simple command: its words, the files it is redirected to, and its heredoc."""

    def __init__(self):
        self.words: list[str] = []
        self.targets: list[str] = []
        self.stdin: str | None = None
        self.background = False


class Reader:
    """Splits a shell command into simple commands; `commands` is in reading order, and the
    commands inside `$(…)` come before the command that uses them."""

    def __init__(self, text: str):
        self.text = text
        self.at = 0
        self.commands: list[Command] = []
        self.heredocs: list[tuple[Command, str, bool]] = []
        self.read_list("")

    def peek(self, token: str) -> bool:
        return self.text.startswith(token, self.at)

    def until(self, token: str) -> str:
        end = self.text.find(token, self.at)
        if end < 0:
            raise Unreadable(token)
        found, self.at = self.text[self.at : end], end + len(token)
        return found

    def read_list(self, closing: str) -> None:
        text = self.text
        command = Command()
        word: str | None = None
        expects = ""  # what the next word is: "" a word, ">" a target, "<" input, "<<" a delimiter

        def end_word():
            nonlocal word, expects
            if word is None:
                return
            if expects == ">":
                command.targets.append(word)
            elif expects == "<<<":
                command.stdin = word
            elif expects in ("<<", "<<-"):
                self.heredocs.append((command, word, expects == "<<-"))
            elif not expects:
                command.words.append(word)
            word, expects = None, ""

        def end_command(background: bool = False):
            nonlocal command
            end_word()
            if command.words or command.targets or background:
                command.background = background
                self.commands.append(command)
            command = Command()

        while self.at < len(text):
            char = text[self.at]
            in_test = bool(command.words) and command.words[0] == "[["
            if closing and char == closing and not in_test:
                self.at += 1
                end_command()
                return
            if char in " \t\r":
                self.at += 1
                end_word()
            elif in_test and word is None and self.peek("]]"):
                self.at += 2
                command.words[0] = "test"  # from here on `&&` and `>` mean what they usually do
            elif char == "\n":
                self.at += 1
                end_command()
                self.read_heredocs()
            elif char == "#" and word is None:
                newline = text.find("\n", self.at)
                self.at = len(text) if newline < 0 else newline
            elif char == "'":
                self.at += 1
                word = (word or "") + self.until("'")
            elif char == '"':
                self.at += 1
                word = (word or "") + self.read_double_quotes()
            elif char == "\\":
                if not self.peek("\\\n"):
                    word = (word or "") + text[self.at + 1 : self.at + 2]
                self.at += 2
            elif char in "$`":
                word = (word or "") + self.read_expansion()
            elif in_test:
                word = (word or "") + char
                self.at += 1
            elif self.peek("&>") or self.peek(">&"):
                descriptor = word is not None and word.isdigit() and char == ">"
                if descriptor:
                    word = None
                end_word()
                self.at += 3 if self.peek("&>>") else 2
                if char == ">" and re.match(r"\d|-", text[self.at : self.at + 1]):
                    self.at += 1  # 2>&1 copies a descriptor, no file
                else:
                    expects = ">"
            elif char in "<>":
                if word is not None and word.isdigit():
                    word = None
                end_word()
                if text[self.at + 1 : self.at + 2] == "(":
                    self.at += 2
                    self.read_list(")")
                    word = "\x01(…)\x02"
                    continue
                for sign in ("<<<", "<<-", "<<", "<>", "<&", "<", ">>", ">|", ">"):
                    if self.peek(sign):
                        self.at += len(sign)
                        expects = ">" if sign[0] == ">" or sign == "<>" else sign
                        break
            elif char == "&":
                double = self.peek("&&")
                self.at += 2 if double else 1
                end_command(background=not double)
            elif char in "|;":
                self.at += 1
                if self.peek("&") and char == "|":
                    self.at += 1
                end_command()
            elif char == "(":
                self.at += 1
                if word is not None and word.endswith("="):
                    self.read_list(")")  # an array: X=(a b)
                    self.commands.pop()
                elif self.peek("("):
                    self.at += 1
                    self.until("))")  # (( arithmetic )), also of `for ((;;))`
                else:
                    end_command()
                    self.read_list(")")
                    # What follows the group: `( … ) > file`, `( … ) &`.
                    command = Command()
            elif char == ")":
                self.at += 1  # a case pattern
                end_command()
            else:
                word = (word or "") + char
                self.at += 1
        if closing:
            raise Unreadable(closing)
        end_command()

    def read_heredocs(self) -> None:
        for command, delimiter, strip_tabs in self.heredocs:
            lines = []
            while self.at < len(self.text):
                end = self.text.find("\n", self.at)
                end = len(self.text) if end < 0 else end
                line = self.text[self.at : end]
                self.at = end + 1
                if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                    break
                lines.append(line)
            command.stdin = "\n".join(lines)
        self.heredocs = []

    def read_double_quotes(self) -> str:
        found = ""
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == '"':
                self.at += 1
                return found
            if char == "\\":
                following = self.text[self.at + 1 : self.at + 2]
                if following != "\n":
                    found += following if following in '$`"\\' else "\\" + following
                self.at += 2
            elif char in "$`":
                found += self.read_expansion()
            else:
                found += char
                self.at += 1
        raise Unreadable('"')

    def read_expansion(self) -> str:
        text = self.text
        if self.peek("`"):
            self.at += 1
            inner = self.until("`")
            self.commands += Reader(inner).commands
            return f"\x01({inner})\x02"
        if self.peek("$(("):
            self.at += 3
            self.until("))")
            return "0"
        if self.peek("$("):
            self.at += 2
            start = self.at
            self.read_list(")")
            return f"\x01({text[start : self.at - 1]})\x02"
        if self.peek("${"):
            self.at += 2
            return f"\x01{self.until('}')}\x02"
        if self.peek("$'"):
            self.at += 2
            return self.until("'")
        name = re.compile(r"\w+|[?$!#@*-]").match(text, self.at + 1)
        if not name:
            self.at += 1
            return "$"
        self.at = name.end()
        return f"\x01{name.group()}\x02"


# ---- what a simple command does ----

KEYWORDS = {"do", "then", "else", "elif", "if", "!", "{", "}", "time", "command", "exec", "builtin"}
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)\+?=(.*)", re.S)
WRITING_MODE = r"""["'](?=[rbtU]*[wax+])[rwaxbtU+]{1,4}["']"""
LITERAL = r"""["'](?P<path>[^"'\n]*)["']"""
# Inline Python or Node code that writes a file. First the calls whose target is a plain literal…
LITERAL_WRITES = re.compile(
    rf"""\bopen\(\s*{LITERAL}\s*,\s*(?:mode\s*=\s*)?{WRITING_MODE}"""
    rf"""|\bPath\(\s*{LITERAL.replace("path", "path2")}\s*\)\.(?:write_text|write_bytes)\("""
    r"""|\b(?:(?:writeFile|appendFile)(?:Sync)?|createWriteStream)\("""
    rf"""\s*{LITERAL.replace("path", "path3")}"""
)
# … then every writing call.
WRITES = re.compile(
    rf"""\bopen\([^\n]*?,\s*(?:mode\s*=\s*)?{WRITING_MODE}"""
    rf"""|\.open\(\s*(?:mode\s*=\s*)?{WRITING_MODE}"""
    r"""|\.(?:write_text|write_bytes)\("""
    r"""|\bshutil\.(?:copy\w*|move)\(|\bos\.(?:rename|replace)\("""
    r"""|\b(?:(?:writeFile|appendFile|copyFile)(?:Sync)?|createWriteStream)\("""
)


class Judge:
    def __init__(self, cwd: str, root: str):
        self.cwd = cwd
        self.root = os.path.realpath(root)
        self.variables = dict(os.environ)

    def resolve(self, word: str) -> str | None:
        """The word with its variables filled in; None when one is unknown."""
        unknown = False

        def fill(match: re.Match) -> str:
            nonlocal unknown
            inner = match.group(1)
            if re.match(r"\(\s*mktemp\b(?!.*\s-p)", inner):
                return "/tmp/mktemp"
            if inner.strip("() ") == "pwd" or inner == "PWD":
                return self.cwd
            if inner in self.variables:
                return self.variables[inner]
            unknown = True
            return ""

        filled = REF.sub(fill, word)
        return None if unknown else filled

    def in_repository(self, word: str) -> bool:
        path = self.resolve(word)
        if path is None:
            return True  # unknown: writing it again with the Write tool costs one call
        path = os.path.realpath(os.path.join(self.cwd, os.path.expanduser(path)))
        return path == self.root or path.startswith(self.root + os.sep)

    def bare(self, words: list[str]) -> list[str]:
        """Without keywords, assignments and wrappers such as `timeout 60` and `env A=1`."""
        while words:
            assignment = ASSIGNMENT.fullmatch(words[0])
            if words[0] in KEYWORDS:
                words = words[1:]
            elif assignment:
                value = self.resolve(assignment.group(2))
                if value is None:
                    self.variables.pop(assignment.group(1), None)
                else:
                    self.variables[assignment.group(1)] = value
                words = words[1:]
            elif words[0] in ("env", "export", "local", "nice", "stdbuf"):
                words = words[1:]
                while words and words[0].startswith("-"):
                    words = words[2:] if words[0] in ("-u", "-n") else words[1:]
            elif words[0] == "timeout":
                words = words[1:]
                while words and words[0].startswith("-"):
                    words = words[2:] if words[0] in ("-k", "-s") else words[1:]
                words = words[1:]
            else:
                break
        return words

    def sentence(self, command: Command) -> str | None:
        words = self.bare(command.words)
        if any(self.in_repository(target) for target in command.targets):
            return WRITE
        if command.background:
            return FOREGROUND
        if not words:
            return None
        name, args = os.path.basename(words[0]), words[1:]
        if name == "cd":
            where = self.resolve(args[0]) if args else os.path.expanduser("~")
            # An unknown folder: stay, so a relative target still counts as ours.
            self.cwd = os.path.normpath(os.path.join(self.cwd, where or "."))
            return None
        if name in ("for", "while", "until", "sleep"):
            return ONE_BY_ONE
        if name in ("nohup", "setsid", "watch"):
            return FOREGROUND
        if name == "sudo":
            return NO_SUDO
        if name == "tail" and any(re.match(r"-\w*[fF]|--follow", arg) for arg in args):
            return FOREGROUND
        if name == "tee":
            files = [arg for arg in args if not arg.startswith("-")]
            return WRITE if any(self.in_repository(file) for file in files) else None
        if name in ("sh", "bash"):
            return self.shell(args, command.stdin)
        if name == "rm":
            return self.remove(args)
        if name == "git":
            return self.git(args)
        if name in ("docker", "docker-compose"):
            return docker(name, args)
        if name == "npm" and re.search(r"(^| )run dev( |$)", " ".join(args)):
            return SERVER
        if name == "npx" and args[:1] == ["vite"] and args[1:2] != ["build"]:
            return SERVER
        if name.endswith("manage.py") and args[:1] == ["runserver"]:
            return SERVER
        if re.fullmatch(r"python[\d.]*|node", name):
            return self.interpreter(name, args, command.stdin)
        return None

    def shell(self, args: list[str], stdin: str | None) -> str | None:
        for arg in args:
            if not arg.startswith("-"):
                return None  # a script file
            if re.fullmatch(r"-\w*c\w*", arg):
                return FOREGROUND
        return self.first(stdin) if stdin else None

    def interpreter(self, name: str, args: list[str], stdin: str | None) -> str | None:
        rest = list(args)
        while rest and rest[0] != "-":
            option = rest.pop(0)
            if not option.startswith("-"):
                script = os.path.basename(option)
                return SERVER if script == "manage.py" and rest[:1] == ["runserver"] else None
            if name == "node":
                if option in ("-e", "--eval", "-p", "--print", "-pe"):
                    return self.code(rest[0] if rest else "")
            elif re.fullmatch(r"-[A-Za-z]*c", option):
                return self.code(rest[0] if rest else "")
            elif option == "-m":
                return None
            elif option in ("-X", "-W"):
                rest = rest[1:]
        return self.code(stdin or "")

    def code(self, code: str) -> str | None:
        """WRITE when the code writes a file, unless every write names a literal path elsewhere."""

        def without_writes_elsewhere(match: re.Match) -> str:
            path = next(filter(None, match.groups()), "")
            ours = not path or "{" in path or self.in_repository(path)
            return match.group() if ours else ""

        return WRITE if WRITES.search(LITERAL_WRITES.sub(without_writes_elsewhere, code)) else None

    def remove(self, args: list[str]) -> str | None:
        options = "".join(arg for arg in args if arg.startswith("-"))
        if not re.search(r"r|R", options):
            return None
        for arg in args:
            path = self.resolve(arg) or ""
            if path.startswith("/") and os.path.normpath(path).count("/") <= 1:
                return NO_WIPE
        return None

    def git(self, args: list[str]) -> str | None:
        rest = list(args)
        while rest and rest[0].startswith("-"):
            rest = rest[2:] if rest[0] in ("-C", "-c") else rest[1:]
        if rest[:1] == ["merge"]:
            return NO_MERGE
        if rest[:1] != ["push"]:
            return None
        if any(re.fullmatch(r"--force|-\w*f\w*|\+.*", arg, re.S) for arg in rest[1:]):
            return NO_FORCE
        refs = [arg for arg in rest[1:] if not arg.startswith("-")][1:]
        for ref in refs:
            if ref.split(":")[-1].removeprefix("refs/heads/") in ("main", "develop"):
                return NOT_PROTECTED
        return None

    def first(self, text: str) -> str | None:
        for command in Reader(text).commands:
            found = self.sentence(command)
            if found:
                return found
        return None


def docker(name: str, args: list[str]) -> str | None:
    rest = list(args)
    compose = name == "docker-compose"
    if rest[:1] == ["compose"]:
        compose, rest = True, rest[1:]
    while rest and rest[0].startswith("-"):
        takes_value = "=" not in rest[0] and rest[0] != "--compatibility"
        rest = rest[2:] if takes_value else rest[1:]
    options = rest[1:]
    if rest[:1] == ["logs"] and any(re.fullmatch(r"-\w*f|--follow", arg) for arg in options):
        return LOG_ONCE
    if compose and rest[:1] == ["up"]:
        detached = any(re.fullmatch(r"-\w*d|--detach|--wait", arg) for arg in options)
        return None if detached else SERVER
    return None


def judge(command: str, cwd: str) -> str | None:
    """The sentence for the first thing in the command that needs one, or None."""
    root = os.environ.get("CLAUDE_PROJECT_DIR") or str(Path(__file__).resolve().parent.parent)
    return Judge(cwd or root, root).first(command)


def main() -> int:
    try:
        call = json.load(sys.stdin)
        sentence = judge(call["tool_input"]["command"], call.get("cwd") or "")
    except Exception as error:
        # 1, never 2: a mistake in here must not stop a session.
        print(f"bash_guard: no opinion ({type(error).__name__})", file=sys.stderr)
        return 1
    if sentence:
        print(sentence, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
