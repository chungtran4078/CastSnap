"""Errors whose message is written for the user."""


class CastSnapError(Exception):
    """Base class: ``str(error)`` can be shown in the UI as is."""


class ProjectError(CastSnapError):
    """The project folder or project.toml cannot be used."""


class VideoError(CastSnapError):
    """The video cannot be opened or decoded."""


class CaptureError(CastSnapError):
    """A frame could not be saved."""
