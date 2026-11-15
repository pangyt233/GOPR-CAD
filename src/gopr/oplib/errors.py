"""Structured library validation errors; no unfiltered kernel diagnostics."""

from ..kernel_util import KernelError


class LibraryError(KernelError):
    def __init__(self, path, expected, actual=None, options=()):
        self.path = str(path)
        self.expected = str(expected)
        self.actual = actual
        self.options = tuple(options)
        super().__init__(
            f"{self.path}: expected {self.expected}; got {actual!r}; "
            f"options: {', '.join(map(str, self.options)) or self.expected}"
        )

    def data(self):
        return {
            "path": self.path,
            "expected": self.expected,
            "actual": self.actual,
            "options": list(self.options),
        }
