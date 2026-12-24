"""One error type for everything the user can fix. The command line turns it into exit code 2."""


class EvalError(Exception):
    """A problem with the test file, the config file or the endpoint, not a failed case."""
