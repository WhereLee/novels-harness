"""Cancellable HTTP streaming transport used by the provider adapters."""

from __future__ import annotations

import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Iterator, Literal, Mapping, Protocol

from .cancel import CancelToken

TransportErrorKind = Literal["timeout", "network", "cancelled"]


class TransportError(Exception):
    def __init__(self, message: str, kind: TransportErrorKind):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    headers: Mapping[str, str]
    body: bytes
    timeout_s: float
    read_timeout_s: float | None = None

    def __post_init__(self) -> None:
        if not self.method:
            raise ValueError("method must not be empty")
        if not self.url:
            raise ValueError("url must not be empty")
        if self.timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        if self.read_timeout_s is not None and self.read_timeout_s <= 0:
            raise ValueError("read_timeout_s must be positive")


class HttpResponse(Protocol):
    status: int
    headers: Mapping[str, str]

    def iter_bytes(self) -> Iterator[bytes]: ...

    def close(self) -> None: ...


class HttpTransport(Protocol):
    def open(self, request: HttpRequest, cancel: CancelToken) -> HttpResponse: ...


class _StaticResponse:
    def __init__(self, status: int, headers: Mapping[str, str], body: bytes):
        self.status = status
        self.headers = dict(headers)
        self._body = body
        self._closed = False

    def iter_bytes(self) -> Iterator[bytes]:
        if not self._closed:
            yield self._body

    def close(self) -> None:
        self._closed = True


class _UrllibResponse:
    def __init__(self, raw: object, cancel: CancelToken):
        self._raw = raw
        self._cancel = cancel
        self.status = int(getattr(raw, "status", 0) or getattr(raw, "getcode")() or 0)
        headers = getattr(raw, "headers", None)
        self.headers = dict(headers.items()) if headers is not None else {}
        self._closed = False
        self._remove_cancel = cancel.add_callback(self.close)

    def iter_bytes(self) -> Iterator[bytes]:
        try:
            while not self._cancel.cancelled:
                try:
                    reader = getattr(self._raw, "read1", None)
                    chunk = (
                        reader(8192)
                        if callable(reader)
                        else self._raw.read(8192)  # type: ignore[attr-defined]
                    )
                except (TimeoutError, socket.timeout) as exc:
                    raise TransportError("HTTP stream read timed out", "timeout") from exc
                except OSError as exc:
                    if self._cancel.cancelled:
                        raise TransportError("HTTP stream was cancelled", "cancelled") from exc
                    raise TransportError("HTTP stream failed", "network") from exc
                if not chunk:
                    return
                yield bytes(chunk)
            raise TransportError("HTTP stream was cancelled", "cancelled")
        finally:
            self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._remove_cancel()
        try:
            self._raw.close()  # type: ignore[attr-defined]
        except OSError:
            pass


class UrllibHttpTransport:
    """Blocking urllib transport with cancel-driven socket teardown."""

    def open(self, request: HttpRequest, cancel: CancelToken) -> HttpResponse:
        cancel.raise_if_cancelled()
        prepared = urllib.request.Request(
            request.url,
            data=request.body,
            headers=dict(request.headers),
            method=request.method,
        )
        try:
            raw = urllib.request.urlopen(prepared, timeout=request.timeout_s)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except OSError:
                body = b""
            headers = dict(exc.headers.items()) if exc.headers is not None else {}
            return _StaticResponse(exc.code, headers, body)
        except (TimeoutError, socket.timeout) as exc:
            raise TransportError("HTTP request timed out", "timeout") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, TimeoutError | socket.timeout):
                raise TransportError("HTTP request timed out", "timeout") from exc
            if cancel.cancelled:
                raise TransportError("HTTP request was cancelled", "cancelled") from exc
            raise TransportError(f"HTTP connection failed: {exc}", "network") from exc
        except OSError as exc:
            if cancel.cancelled:
                raise TransportError("HTTP request was cancelled", "cancelled") from exc
            raise TransportError(f"HTTP connection failed: {exc}", "network") from exc
        if request.read_timeout_s is not None:
            _set_read_timeout(raw, request.read_timeout_s)
        return _UrllibResponse(raw, cancel)


def _set_read_timeout(raw: object, timeout_s: float) -> None:
    """Apply an idle read deadline to the live HTTP socket when available."""

    try:
        socket_io = raw.fp.raw  # type: ignore[attr-defined]
        socket_io._sock.settimeout(timeout_s)  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return


__all__ = [
    "HttpRequest",
    "HttpResponse",
    "HttpTransport",
    "TransportError",
    "TransportErrorKind",
    "UrllibHttpTransport",
]
