# Error messages: the house style

Every failure Afterglow shows says, in this order:

1. **What happened, in the person's words, naming the exact thing:** the file name, the
   remote by model ("Harmony 882"), the device, activity or command by the label the person
   gave it. Never an id, an exception class, a field or format name (skin, GSPM, SsIr,
   libconcord), an offset, or a byte count nobody can act on.
2. **What is safe:** "Nothing was sent to the remote." / "The remote was not changed." /
   "Your project is unchanged." - or the honest opposite ("the remote may not start normally
   until a configuration is written to it").
3. **What to do next:** one or two concrete steps, most likely first, using the app's own
   names (File > Import .ezhex, Read from Remote, Settings > Remote connection).
4. **Whose it is, when it is not the person's.** A limit of Afterglow: "Afterglow cannot ...
   yet - your file is fine." A fault in Afterglow: "This is a fault in Afterglow, not
   something you did." Only a fault asks for a report, always the same way: "Help > Save a
   Problem Report, then send that file on Discord or GitHub."
5. **Technical detail last,** out of the main text: one line under the box's Show Details
   (or a `Details:` line in the Flash log for a fault), the full exception, traceback and
   libconcord trace in the log. Every failure shown is logged first.
6. **Plain form:** whole sentences; ASCII only; ' - ' as separator; names in plain quotes,
   never Python repr; no "Error:" or "FAILED:" followed by a fragment. The visible part is at
   most three sentences plus the next step.
7. **One message, one unit:** whole sentences with named fields (`{file}`, `{model}`), kept
   in one place, never glued from fragments like `"{what}: {reason}"` - the window can be
   translated (`afterglow/i18n.py`), and a translator needs the whole message. The log and
   what is under Show Details for whoever helps stay English.

## Where it is done

- `afterglow/problems.py`: the shared sentences (`TEXT`, `say`), `Problem` (a failure whose
  text is written for the person; `fault = True` for Afterglow's own), and
  `explain(exc, doing, file) -> Said`, the one place an exception becomes what is shown:
  - known failures keep their own words: `Problem`, `limits.TooMuch`, `concord.RemoteError`,
    `concord.NotAvailable`, `remotes.UnknownRemote` (said by what was being done), file
    errors by errno, damaged archives, a non-project chosen in Open Project;
  - an unknown `ValueError` shows its own sentence, then "If this does not make sense, it
    may be a fault in Afterglow" and the report path;
  - anything else is a fault: what did not happen, "This is a fault in Afterglow", the
    report path; the class and message only in `details`.
- `concord.said_for(code, operation)`: libconcord's error codes per operation (connect,
  identify, read, write, learn...), as what they mean for the person. libconcord's own
  sentence goes to `RemoteError.details`.
- `gui/problem_box.py`: the one box: text, Show Details, and a "Save a Problem Report..."
  button for faults only. `report(parent, title, exc, doing, file)` logs and shows.
- Builds: a failed build is a `FAILED:` line in the Flash log ("The configuration was not
  built - nothing was sent to the remote." and the reason); only a fault also gets the box.

## Three examples

| Before | After |
|---|---|
| `no profile for identity {'arch': 8, 'skin': 47, ...} (skin 47 is a Harmony 882). Afterglow has profiles for: ...` | Afterglow cannot open configurations from the Harmony 882 yet. Your file is fine, and nothing was changed. If you share the file with us (Discord or GitHub), it helps us add the Harmony 882. |
| `FAILED: learning an IR code: Invalid data received from remote` | The Harmony heard a signal but could not read it. Nothing was saved. Hold the original remote 5 to 10 cm (2 to 4 inches) from the front of the Harmony, pointing at it, press the key briefly once, and try again. |
| `FAILED: build did not complete` / `'.'` | The configuration was not built - nothing was sent to the remote. This is a fault in Afterglow, not something you did. Please send us a problem report: Help > Save a Problem Report, then send that file on Discord or GitHub. |

The learning distance is Logitech's: the One, 900, 510 and 550 manuals give 5-10 cm, the
SST-768's "2 to 4 inches"; the 555, 650, 700 and 1100 manuals give none.
