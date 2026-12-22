"""Exceptions for SolarEdge Web."""


class SolarEdgeWebException(Exception):
    """General SolarEdge Web exception."""


class SolarEdgeWebAuthException(SolarEdgeWebException):
    """Authentication exception."""
