# Native API TCP throughput receiver

`MeasureTcpThroughput` needs a receiver that implements the TCP1/ACK1 protocol. The reference receiver is `tools/tcp_receiver.py` and binds to loopback by default.

From the repository root, start it with:

```bash
python3 native/cpu-frequency/tools/tcp_receiver.py --port 8765
```

It listens only on `127.0.0.1:8765` unless `--bind` is explicitly set. It accepts at most 16 concurrent streams and 64 MiB per stream, drains payloads without storing them, and closes each connection after its acknowledgement. Stop it with Ctrl-C. To use a remote controlled endpoint, set `--bind` to that endpoint's intended interface address and make sure the configured port is reachable from the 1C client. Do not bind this test receiver to a public interface.

After `CpuFrequencyProbe` is loaded in the 1C client, call the component method with the same host and port:

```bsl
Измеритель = Новый("AddIn.CpuFrequencyProbe.CpuProbe");
JSONРезультата = Измеритель.MeasureTcpThroughput(
    "127.0.0.1", 8765, 1048576, 4);
```

The arguments are hostname, port, bytes per stream, and number of simultaneous streams. The Native API caps each stream at 64 MiB, the aggregate payload at 256 MiB, streams at 16, and socket waits at 120 seconds.

Each connection sends a 12-byte header (`TCP1` followed by an unsigned 64-bit big-endian payload length), then that many payload bytes. The current client payload is the repeated byte `0x5a`. The receiver drains the payload and replies with a 12-byte acknowledgement (`ACK1` followed by the unsigned 64-bit big-endian byte count). The timing excludes DNS and TCP connection setup and ends after the client has received every acknowledgement.

A loopback run verifies connection, payload, acknowledgement, timeout, and multi-stream handling. Its throughput is a functional local measurement and should not be interpreted as the capacity of a network link.
