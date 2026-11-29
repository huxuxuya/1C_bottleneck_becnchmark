#!/usr/bin/env python3
"""Reference ECHO/LOAD endpoint for the Native API 072 loaded-RTT probe.

Safe local launch:
    python3 native/cpu-frequency/tools/loaded_rtt_endpoint.py --port 8766

The listener binds only to 127.0.0.1 by default. Use --bind only for an
explicitly controlled test endpoint. The service supports two TCP roles:

* ECHO: the client sends ``ECHO`` once, then repeated 8-byte big-endian
  sequence numbers. The server echoes each sequence number on the same socket.
* LOAD: the client sends ``LOAD`` once, then a continuous payload stream. It
  half-closes its write side when the duration/byte limit is reached. The
  server drains to EOF and responds with ``LACK`` plus the received byte count
  as an unsigned 64-bit big-endian integer.

Connections, payload bytes, echo request count, and total per-connection time
are bounded. Payload contents are discarded rather than stored.
"""

from __future__ import annotations

import argparse
import socket
import socketserver
import struct
import sys
import threading
import time


U64 = struct.Struct("!Q")
MAX_LOAD_BYTES = 256 * 1024 * 1024
MAX_CONNECTIONS = 32
MAX_ECHO_REQUESTS = 10501
CHUNK_SIZE = 64 * 1024


class ProtocolError(Exception):
    pass


class BoundedThreadingTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = MAX_CONNECTIONS

    def __init__(self, address, handler, max_connections: int):
        self._slots = threading.BoundedSemaphore(max_connections)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


class LoadedRttHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self._deadline = time.monotonic() + self.server.client_timeout_seconds
        try:
            role = self._receive_exact(4)
            if role == b"ECHO":
                self._serve_echo()
            elif role == b"LOAD":
                self._serve_load()
            else:
                raise ProtocolError(f"unknown role {role!r}")
        except (OSError, ProtocolError) as error:
            print(f"{self.client_address[0]}:{self.client_address[1]}: {error}", file=sys.stderr, flush=True)

    def _set_remaining_timeout(self):
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("client exceeded the total connection timeout")
        self.request.settimeout(remaining)

    def _receive_exact(self, size: int) -> bytes:
        parts = bytearray()
        while len(parts) < size:
            self._set_remaining_timeout()
            chunk = self.request.recv(size - len(parts))
            if not chunk:
                raise ProtocolError("client closed before sending a complete frame")
            parts.extend(chunk)
        return bytes(parts)

    def _serve_echo(self):
        sequence_count = 0
        while sequence_count < self.server.max_echo_requests:
            self._set_remaining_timeout()
            try:
                sequence = self.request.recv(U64.size)
            except socket.timeout:
                raise
            if not sequence:
                break
            while len(sequence) < U64.size:
                sequence += self._receive_exact(U64.size - len(sequence))
            self.request.sendall(sequence)
            sequence_count += 1
        print(f"{self.client_address[0]}:{self.client_address[1]} echoed {sequence_count} requests", flush=True)

    def _serve_load(self):
        received = 0
        while True:
            self._set_remaining_timeout()
            chunk = self.request.recv(CHUNK_SIZE)
            if not chunk:
                break
            received += len(chunk)
            if received > self.server.max_load_bytes:
                raise ProtocolError(f"load exceeded {self.server.max_load_bytes} bytes")
        self._set_remaining_timeout()
        self.request.sendall(b"LACK" + U64.pack(received))
        print(f"{self.client_address[0]}:{self.client_address[1]} drained {received} load bytes", flush=True)


def bounded_int(label: str, minimum: int, maximum: int):
    def parse(value: str) -> int:
        try:
            parsed = int(value, 10)
        except ValueError as error:
            raise argparse.ArgumentTypeError(f"{label} must be an integer") from error
        if not minimum <= parsed <= maximum:
            raise argparse.ArgumentTypeError(f"{label} must be in {minimum}..{maximum}")
        return parsed

    return parse


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bind",
        default="127.0.0.1",
        help="listener address (default: 127.0.0.1; use an explicit address for a controlled remote endpoint)",
    )
    parser.add_argument("--port", type=bounded_int("port", 0, 65535), default=8766, help="TCP port (0 chooses an ephemeral port)")
    parser.add_argument(
        "--max-load-bytes",
        type=bounded_int("max-load-bytes", 1, MAX_LOAD_BYTES),
        default=MAX_LOAD_BYTES,
        help=f"maximum load payload drained on one connection (default: {MAX_LOAD_BYTES})",
    )
    parser.add_argument(
        "--max-connections",
        type=bounded_int("max-connections", 2, MAX_CONNECTIONS),
        default=MAX_CONNECTIONS,
        help=f"maximum concurrent TCP sessions (default: {MAX_CONNECTIONS})",
    )
    parser.add_argument(
        "--max-echo-requests",
        type=bounded_int("max-echo-requests", 1, 100_000),
        default=MAX_ECHO_REQUESTS,
        help=f"maximum sequence echoes on one connection (default: {MAX_ECHO_REQUESTS})",
    )
    parser.add_argument(
        "--client-timeout-seconds",
        type=bounded_int("client-timeout-seconds", 1, 600),
        default=60,
        help="absolute time limit per TCP session (default: 60)",
    )
    args = parser.parse_args()

    try:
        with BoundedThreadingTCPServer((args.bind, args.port), LoadedRttHandler, args.max_connections) as server:
            server.max_load_bytes = args.max_load_bytes
            server.max_echo_requests = args.max_echo_requests
            server.client_timeout_seconds = args.client_timeout_seconds
            host, port = server.server_address[:2]
            print(f"ECHO/LOAD endpoint listening on {host}:{port}; Ctrl-C to stop", flush=True)
            server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        return 0
    except OSError as error:
        print(f"could not start ECHO/LOAD endpoint: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
