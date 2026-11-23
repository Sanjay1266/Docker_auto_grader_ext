class AutoGraderException(Exception):
    """Base exception for Auto-Grader platform."""
    pass


class RosterValidationError(AutoGraderException):
    """Raised when an uploaded roster fails validation or parsing."""
    pass


class DockerHubError(AutoGraderException):
    """Raised when Docker Hub querying fails or hits critical errors."""
    pass


class ContainerExecutionError(AutoGraderException):
    """Raised when Docker container execution encounters fatal errors."""
    pass


class JobNotFoundError(AutoGraderException):
    """Raised when a requested grading job ID cannot be found."""
    pass
