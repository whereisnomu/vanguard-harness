"""Bounded XML parsing for untrusted local or remote data."""

from xml.parsers import expat
from xml.etree import ElementTree as ET


class UnsafeXML(ValueError):
    """The document exceeds the accepted XML subset or resource limits."""


def parse_xml(data, *, max_bytes=1024 * 1024, max_depth=48, max_nodes=20000):
    """Reject declarations before building a tree, including in UTF-16 input."""
    if not isinstance(data, bytes) or len(data) > max_bytes:
        raise UnsafeXML("XML exceeds byte limit")
    parser = expat.ParserCreate()
    depth = nodes = 0

    def forbidden(*_args):
        raise UnsafeXML("DTD and entity declarations are not accepted")

    def start(_name, _attrs):
        nonlocal depth, nodes
        depth += 1
        nodes += 1
        if depth > max_depth or nodes > max_nodes:
            raise UnsafeXML("XML exceeds structural limits")

    def end(_name):
        nonlocal depth
        depth -= 1

    parser.StartDoctypeDeclHandler = forbidden
    parser.EntityDeclHandler = forbidden
    parser.ExternalEntityRefHandler = forbidden
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(data, True)
        return ET.fromstring(data)
    except UnsafeXML:
        raise
    except (expat.ExpatError, ET.ParseError, LookupError, ValueError) as exc:
        raise UnsafeXML("Invalid XML") from exc
