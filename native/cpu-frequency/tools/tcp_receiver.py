#!/usr/bin/env python3
"""Reference TCP receiver for CpuFrequencyProbe.MeasureTcpThroughput.

Safe local launch:
    python3 native/cpu-frequency/tools/tcp_receiver.py --port 8765

By default the listener binds only to 127.0.0.1. Override --bind only for a
controlled endpoint that should be reachable from another host.

Each TCP connection carries a 12-byte request header: ASCII ``TCP1`` followed
by an unsigned 64-bit big-endian payload length. The receiver drains that many
payload bytes, then sends ASCII ``ACK1`` and the unsigned 64-bit big-endian
number of bytes received. The connection is closed after the acknowledgement.
Payload contents are ignored; payload sizes and concurrent clients are capped.
"""

from __future__ import annotations

import argparse
import socket
import socketserver
import struct
import sys
import threading
import time


HEADER = struct.Struct("!4sQ")
CHUNK_SIZE = 64 * 1024
MAX_STREAMS = 16
MAX_BYTES_PER_STREAM = 64 * 1024 * 1024


class ProtocolError(Exception):
    pass


class BoundedThreadingTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = MAX_STREAMS

    def __init__(self, address, handler, max_streams: int):
        self._slots = threading.BoundedSemaphore(max_streams)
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


class TcpReceiverHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self._deadline = time.monotonic() + self.server.client_timeout_seconds
        try:
            header = self._receive_exact(HEADER.size)
            magic, payload_size = HEADER.unpack(header)
            if magic != b"TCP1":
                raise ProtocolError("invalid request magic")
            if payload_size < 1 or payload_size > self.server.max_bytes_per_stream:
                raise ProtocolError(
                    f"payload length {payload_size} outside 1..{self.server.max_bytes_per_stream}"
                )

            remaining = payload_size
            while remaining:
                self._set_remaining_timeout()
                chunk = self.request.recv(min(remaining, CHUNK_SIZE))
                if not chunk:
                    raise ProtocolError(f"client closed with {remaining} payload bytes outstanding")
                remaining -= len(chunk)

            self._set_remaining_timeout()
            self.request.sendall(HEADER.pack(b"ACK1", payload_size))
            print(
                f"{self.client_address[0]}:{self.client_address[1]} received {payload_size} bytes",
                flush=True,
            )
        except (OSError, ProtocolError) as error:
            print(f"{self.client_address[0]}:{self.client_address[1]}: {error}", file=sys.stderr, flush=True)

    def _receive_exact(self, size: int) -> bytes:
        parts = bytearray()
        while len(parts) < size:
            self._set_remaining_timeout()
            chunk = self.request.recv(size - len(parts))
            if not chunk:
                raise ProtocolError("client closed before sending the full header")
            parts.extend(chunk)
        return bytes(parts)

    def _set_remaining_timeout(self):
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("client exceeded the total connection timeout")
        self.request.settimeout(remaining)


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
        help="listener address (default: 127.0.0.1; use an explicit address for a remote controlled endpoint)",
    )
    parser.add_argument("--port", type=bounded_int("port", 0, 65535), default=8765, help="TCP port (0 chooses an ephemeral port)")
    parser.add_argument(
        "--max-bytes-per-stream",
        type=bounded_int("max-bytes-per-stream", 1, MAX_BYTES_PER_STREAM),
        default=MAX_BYTES_PER_STREAM,
        help=f"maximum payload accepted on each connection (default: {MAX_BYTES_PER_STREAM})",
    )
    parser.add_argument(
        "--max-streams",
        type=bounded_int("max-streams", 1, MAX_STREAMS),
        default=MAX_STREAMS,
        help=f"maximum concurrent client connections (default: {MAX_STREAMS})",
    )
    parser.add_argument(
        "--client-timeout-seconds",
        type=bounded_int("client-timeout-seconds", 1, 300),
        default=60,
        help="socket timeout for each client connection (default: 60)",
    )
    args = parser.parse_args()

    try:
        with BoundedThreadingTCPServer((args.bind, args.port), TcpReceiverHandler, args.max_streams) as server:
            server.max_bytes_per_stream = args.max_bytes_per_stream
            server.client_timeout_seconds = args.client_timeout_seconds
            host, port = server.server_address[:2]
            print(f"TCP1/ACK1 receiver listening on {host}:{port}; Ctrl-C to stop", flush=True)
            server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        return 0
    except OSError as error:
        print(f"could not start TCP receiver: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
