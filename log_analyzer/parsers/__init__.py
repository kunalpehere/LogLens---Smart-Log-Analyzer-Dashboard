"""A parser protocol with explicit selection; no format guessing."""

from typing import Protocol

from log_analyzer.models import LogFormat, ParseOutcome, ScanOptions
from .jsonl import JsonLinesParser
from .text import TextParser
from .fix44 import Fix44Parser


class LineParser(Protocol):
    def parse(self, line: str, options: ScanOptions) -> ParseOutcome: ...


def get_parser(format: LogFormat) -> LineParser:
    return {LogFormat.TEXT: TextParser, LogFormat.JSONL: JsonLinesParser}[format]()


def get_fix_parser() -> Fix44Parser:
    """Return the separately typed FIX parser; it is not a generic line parser."""
    return Fix44Parser()
