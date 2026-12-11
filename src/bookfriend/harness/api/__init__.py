"""Projection API, mux protocol, and client stream state machine."""

from .contract import (
    CONTRACT_VERSION,
    EXTENSIONS,
    build_contract_fixture,
    patch_entries,
    projection_entries,
    snapshot_contract,
    view_schema,
    write_contract_fixture,
)
from .controller import HarnessSessionService, ServiceError
from .mux import MuxConnection, StreamHandle
from .protocol import (
    CLIENT_FRAME_TYPES,
    ERROR_CODES,
    PROJECTION_KEYS,
    SERVER_FRAME_TYPES,
    ProtocolError,
    decode_client_frame,
    decode_server_frame,
    end_frame,
    error_frame,
    item_frame,
    open_frame,
)
from .stream import ProjectionStream, StreamProtocolError

__all__ = [
    "CLIENT_FRAME_TYPES",
    "CONTRACT_VERSION",
    "ERROR_CODES",
    "EXTENSIONS",
    "HarnessSessionService",
    "MuxConnection",
    "PROJECTION_KEYS",
    "ProjectionStream",
    "ProtocolError",
    "SERVER_FRAME_TYPES",
    "ServiceError",
    "StreamHandle",
    "StreamProtocolError",
    "build_contract_fixture",
    "decode_client_frame",
    "decode_server_frame",
    "end_frame",
    "error_frame",
    "item_frame",
    "open_frame",
    "patch_entries",
    "projection_entries",
    "snapshot_contract",
    "view_schema",
    "write_contract_fixture",
]
