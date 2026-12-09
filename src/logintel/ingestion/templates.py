"""Stateless normalization of HDFS message parameters."""

import hashlib
import re

NORMALIZATION_VERSION = "hdfs-regex-v1"

_BLOCK = r"(?<![\w-])blk_-?[0-9]+(?![\w-]|\.[0-9])"
_BLOCK_ID = re.compile(_BLOCK)
_OCTET = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"

# The first match consumes the complete token. A path can contain a block ID,
# and the leading slash on a Java IPv4 endpoint takes precedence over a path.
_PARAMETER = re.compile(
    rf"(?P<network>(?<![\w./-])(?P<slash>/?)"
    rf"(?:{_OCTET}\.){{3}}{_OCTET}(?::(?P<port>[0-9]{{1,5}})|(?!:[0-9]))"
    r"(?![\w/-]|\.[\w.]))"
    r"|(?P<path>(?<![\w/>])/[\w./~@%+=-]*[\w/~@%+=-])"
    rf"|{_BLOCK}"
)
_NUMERIC = re.compile(
    r"(\b(?:PacketResponder(?: <BLOCK>)?|size) )[+-]?[0-9]+(?![\w-]|\.[0-9])"
)


def extract_block_ids(message: str) -> tuple[str, ...]:
    """Return distinct block identifiers in the order they first occur."""
    return tuple(dict.fromkeys(_BLOCK_ID.findall(message)))


def _placeholder(match: re.Match[str]) -> str:
    if match.lastgroup == "network":
        port = match["port"]
        if port is None:
            return match["slash"] + "<IP>"
        suffix = "<PORT>" if int(port) <= 65535 else port
        return f"{match['slash']}<IP>:{suffix}"
    if match.lastgroup == "path":
        return "<PATH>"
    return "<BLOCK>"


def normalize_message(message: str) -> str:
    """Replace observed variable tokens and fold whitespace, preserving case."""
    with_placeholders = _PARAMETER.sub(_placeholder, " ".join(message.split()))
    return _NUMERIC.sub(r"\g<1><NUM>", with_placeholders)


def template_identifier(component: str, template: str) -> str:
    """Hash the version, component and template as NUL-separated UTF-8 fields."""
    if "\0" in component:
        raise ValueError("Component cannot contain a NUL separator")
    canonical = f"{NORMALIZATION_VERSION}\0{component}\0{template}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
