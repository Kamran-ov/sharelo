"""What Claude costs, in whole nano-dollars per token ($1 per million tokens = 1000). The only place
with prices. Source: platform.claude.com/docs/en/about-claude/pricing

A model without a line here cannot be used: its cost could not be counted (`settings.py`)."""

import datetime
from dataclasses import dataclass

CHECKED = datetime.date(2027, 1, 2)
NANO = 1_000_000_000  # in a dollar

# A longer prompt has the second list of prices, for all its tokens.
LONG_PROMPT = 100_000
# The most one picture can have, whatever its size (docs: "Vision", Claude 4.7 and later).
PICTURE_TOKENS = 4_784
# What the API adds on its own, for example to explain the form of the answer. "Slightly", it says.
ADDED_TOKENS = 4_000


@dataclass(frozen=True)
class Prices:
    input: int
    cache_write: int
    cache_read: int
    output: int


@dataclass(frozen=True)
class Usage:
    input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0

    @property
    def prompt(self) -> int:
        return self.input + self.cache_write + self.cache_read


_HAIKU_55 = Prices(input=100, cache_write=125, cache_read=10, output=500)
_HAIKU_55_LONG = Prices(input=500, cache_write=625, cache_read=50, output=2_500)
_SONNET_56 = Prices(input=2_000, cache_write=2_500, cache_read=100, output=10_000)
_OPUS_56 = Prices(input=4_000, cache_write=5_000, cache_read=200, output=20_000)

# (up to LONG_PROMPT tokens, above)
PRICES: dict[str, tuple[Prices, Prices]] = {
    "claude-haiku-5-5": (_HAIKU_55, _HAIKU_55_LONG),
    "claude-sonnet-5-6": (_SONNET_56, _SONNET_56),
    "claude-opus-5-6": (_OPUS_56, _OPUS_56),
}


def cost(model: str, usage: Usage) -> int:
    short, long = PRICES[model]
    p = long if usage.prompt > LONG_PROMPT else short
    return (
        usage.input * p.input
        + usage.cache_write * p.cache_write
        + usage.cache_read * p.cache_read
        + usage.output * p.output
    )


def highest(model: str, pictures: int, text_bytes: int, max_tokens: int) -> int:
    """No call can cost more. A token is never shorter than one byte of the text."""
    prompt = pictures * PICTURE_TOKENS + text_bytes + ADDED_TOKENS
    return cost(model, Usage(input=prompt, output=max_tokens))


def dollars(nano: int) -> str:
    """Such as $0.0123, rounded up: a cost is never shown smaller than it is."""
    tenth_of_a_cent = -(-nano // (NANO // 10_000))
    whole, rest = divmod(tenth_of_a_cent, 10_000)
    return f"${whole}.{rest:04d}"
