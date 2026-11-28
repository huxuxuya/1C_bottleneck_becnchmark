# GetProcessInfo

The Native API method `GetProcessInfo` (`ПолучитьИнформациюОПроцессе`) accepts
an optional Boolean `includeMemory`, defaulting to `False`, and returns JSON
schema version 1 for the process executing the call. Use the default for
per-request PID grouping; pass `True` when taking memory snapshots.

| Field | Meaning |
|---|---|
| `processId` | Current operating-system process ID. |
| `nodeName` | Host name reported by the operating system. |
| `startTimeUtc` | Process creation time in UTC, to millisecond presentation precision. |
| `uptimeMs` | Current UTC time minus process creation time; system clock adjustments can affect this value. |
| `residentSetBytes` | Current resident memory (Linux RSS, Windows working set, or macOS resident size). |
| `privateBytes` | Linux private clean + dirty pages or Windows private usage. macOS reports its different physical-footprint measure separately. |
| `privateFootprintBytes` | macOS process physical footprint; unavailable on platforms that do not expose this measure through the API. |
| `unavailable` | Object mapping each null field to a short reason. |

Every field is present. An unavailable value is `null`, with a corresponding
entry in `unavailable`. When `includeMemory` is `False`, memory fields are
`null` with the reason `Memory collection was not requested.` Memory values
cover the whole operating-system
process, including all of its 1C sessions; they do not measure an individual
session's memory. In probes 032 and 033, compare snapshots around BSL work as a
process-level signal and account for other activity in that same process.

PID and node can identify process groups for probes 029 and 035. Process start
time and age support process-start observations in probe 031. This API only
reports the process that handles the current call; it does not enumerate
cluster processes or guarantee which process will handle a later call.
