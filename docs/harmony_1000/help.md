# Harmony 1000 Help and the Remote Assistant

Two features a build adds to every activity and to Off, both built from the activity's
own start (`backends/harmony_1000/generate.py`, planned in `activities.py`). Their screens
are clones of blank templates the scaffold carries (`HelpQuestion`, `HelpInstruction`,
`AssistantInfo`, `AssistantQuestion`); their words come from `catalogue.py`. The format of
a screen and its actions is in [configuration.md](configuration.md).

## Help (Synchronize)

The top bar's **Ajuda / Help** button (and, for Off, the Help key on the activity list)
raises `Virtual_ButtonClick_Help`, which the running activity binds to the first Help
screen. Help walks the activity's start one device at a time, re-sending a code when the
owner says it did not work.

A flow is `<activity>_Synchronize_Step<n>_<device>_<tag>.<screen>`, `<tag>` being `PowerOn`,
`PowerOff` or `SetInput <input>`. It begins at `Step0_Confirmation`, which re-sends the
whole start and asks whether that fixed it; **Yes** returns to the activity, **No** goes to
the first step.

Each step has four screens (one per code the start sends):

| Screen | Asks | No | Yes |
|---|---|---|---|
| `Main` | is the device on / set? (re-sends on entry) | re-send, go to `NowWorking` | next step |
| `NowWorking` | is it on / set now? | re-send, go to `Working` | `Confirmation` |
| `Working` | is it on / set? | re-send, go to `NowWorking` | `Confirmation` |
| `Confirmation` | did that fix it? | next step | the activity |

Every code is re-sent as Logitech's Help re-sends it. A device whose power is a single
toggle gets the toggle again on every No, so each answer flips it and the owner steers it
on ("Is the PVR on?", No, "Now is the PVR on?", ...). An input of several presses (a source
key, then the television's menu) is re-sent whole, with the pauses between its presses.
A device the remote has no power code for is asked about all the same, and No repeats the
question, as in Logitech's. One `Main` screen with an **OK** button and the wording "Make
sure ..." is for what has nothing to answer No to: an input reached by stepping, and a device
the activity uses that is always on (it has no power state; one such step is in the 2010
configuration). The
last step's Yes, and either answer on the last `Confirmation`, return to the activity (to
the activity list, for Off).

A step's **No** button re-sends the device's code and then changes screen
(`Infrared.flush` carries the screen change, so the code goes out first).

## The Remote Assistant

When an activity starts (and when Off switches everything off), the start ends with
`State.evaluate($HarmonyAssistantVisibility, ...)`, which shows a prompt or goes straight to
the screen. The setting is a remote setting, not the configuration's: the state is not
remembered, so a build only sets a starting value (`settings.remote_assistant`: `normal`
the default, `basic`, or `off`), and the remote's own Remote Assistant setting governs it
from then on. The value chooses the screen: Basic shows two notices, Normal a notice and an
offer to hide the Assistant, off nothing.

| Screen | Says |
|---|---|
| `Basic1` | the system is set up (for Off: welcome) |
| `Basic2` | press Help if a device is wrong (for Off: it thinks everything is off) |
| `Normal` | same as `Basic2`, then offers to hide the Assistant |
| `Normal_Suppress` | hide the Remote Assistant? |
| `Normal_Suppress_Info` | hide it for good from the software |
