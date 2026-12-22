# Controlled first write

A developer's tool, from the command line only. The application writes an experimental
remote the way it writes a verified one: Flash to Remote warns that support is
experimental, saves what is on the remote to `Dumps/` and only then writes. This stricter
workflow - back up, write, read back and compare, restore - is kept for studying a new
remote, not for testers: its typed phrases and read-back comparisons failed good writes
(a remote rewrites its own `platformconfig/` files after a write) and stopped no one.

```bash
afterglow-first-write prepare candidate.ezhex \
  --recovery recovery.ezhex \
  --report first-write.json

# Review first-write.json, especially validation and changes.
afterglow-first-write apply first-write.json

# Wait until the remote has rebooted and reappeared on USB.
afterglow-first-write readback first-write.json --out readback.ezhex

# At any point after a write started: put the remote's own configuration back.
afterglow-first-write restore first-write.json
```

`prepare` requires the artifact's profile to be `experimental`. It validates the EZHex
envelope and the backend-native payload, identifies the attached remote, reads its current
configuration, makes a second recovery copy, and records hashes plus a native change report.
It refuses to overwrite any of those files.

`apply` revalidates all three files and the connected identity, then requires the exact phrase
stored in the reviewed report. Before calling the transport it durably changes the report state
to `write-started`. If the process or USB connection fails, the state becomes
`write-outcome-unknown` and another apply is refused. Determine the actual state with readback;
never retry merely because the remote disappeared while rebooting.

`readback` accepts a completed or uncertain write, identifies the same physical target, saves a
new configuration without overwriting an existing file, validates it independently, and compares
its payload hash with the candidate. Only an exact match changes the report to
`readback-verified`.

`restore` writes back only the recovery recorded in the report, after checking its digest and
the attached remote's identity again, and requires its own phrase. It is the way back
when the remote does not boot what was written, so the remote may be in Safe Mode: its chips
and board must still match the report. Unlike `apply`, an uncertain or interrupted restore may
be repeated: writing the remote's own configuration again is the recovery itself.

Both write from a private copy of the file made as its digest is checked, so a file replaced
while the phrase is awaited is not what reaches the remote.

The report is evidence for review, not an automatic promotion. Set a profile to `verified` only
after the remote also boots and the changed controls work on real equipment.
