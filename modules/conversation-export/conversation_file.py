"""Reads and writes bilbo conversation files, which are the only state of the exports that use this."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SUFFIX = ".bilbo-conversation.jsonl"
MARKER = ".last-good-run"


def encode(line: dict) -> str:
    return json.dumps(line, ensure_ascii=False, separators=(",", ":"))


@dataclass
class Chatfile:
    path: Path
    chat: str
    part: str
    header: dict = field(default_factory=dict)
    head: str = ""
    # Each message as its bytes on disk and what they say: a line nobody changed is written back as it was.
    lines: list[tuple[str, dict]] = field(default_factory=list)
    before: bytes = b""
    broken: bool = False

    def set_header(self, header: dict) -> None:
        self.header, self.head = header, encode(header)

    def content(self) -> bytes:
        return "".join(f"{line}\n" for line in (self.head, *(raw for raw, _ in self.lines))).encode()


def load(path: Path, prefix: str = "") -> Chatfile:
    """The file `<chat>.<part>` + SUFFIX, whose header id has to be `prefix` and the chat."""
    chat_id, _, part = path.name.removesuffix(SUFFIX).rpartition(".")
    chat = Chatfile(path, chat_id, part, before=path.read_bytes())
    chat.broken = not chat.before.endswith(b"\n")
    # Not splitlines(): a message may hold U+2028, which ends no line of the file.
    for number, raw in enumerate(chat.before.split(b"\n")[:-1]):
        try:
            text = raw.decode()
            line = json.loads(text)
            if number == 0:
                if (line["id"], line["part"]) != (prefix + chat_id, part) or not isinstance(line["name"], str):
                    chat.broken = True
                chat.header, chat.head = line, text
            else:
                if not isinstance(line["id"], str) or not isinstance(line["from"], str):
                    raise TypeError
                datetime.fromisoformat(line["at"])
                chat.lines.append((text, line))
        except (ValueError, KeyError, TypeError):
            chat.broken = True
    return chat


def write(path: Path, data: bytes) -> None:
    temp = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with open(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(descriptor)
    os.replace(temp, path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
