# Harmony 890 and 895 configuration: architecture 10

The Harmony 890 and 895 are the 880 and the 885 with a radio for a wireless extender. Their
configuration is the 880's ([image.md](image.md)) in another container: the same screens,
drawing instructions, commands, lists, timers and fonts, with the header's places in another
order, starting values in one block of memory, and one table more, for the extender. This
document records the container and where the platform differs; everything else is as
image.md says.

**Status: experimental, and run nowhere.** Afterglow opens these configurations as projects
and builds one from a project. **No firmware of an 890 or 895 is held, so no build has run
even in an emulator, and none has been written to a real remote.** Afterglow does not write
to them: `write_off` in their profiles turns that off, whichever way it is asked for. What is
said below comes from four whole files, two of the 890 (two owners) and two of the 895. Each
reads to its last byte and writes back unchanged (`backends/harmony_880/arch10.py`), and a
build holds the same structures.

Marks: [observed] is in every file held; [inferred] is our reading of it; [880] is taken from
the 880, whose firmware was read, and not seen on these remotes.

The order of the places was first drawn up by Danny Bloe in
[harmony-explorations](https://github.com/dannybloe/harmony-explorations) (MIT licence); two
of them, the variables and the value maps, are corrected here.

## Identity and address space

| Field | Value |
| --- | --- |
| architecture (`PROTOCOL`) | 10 |
| skin | 19 (890), 23 (895); 40 is the 890 Pro, 21 the 892 and 25 the 897, of which no file is held |
| flash | `0x01:0x49` |
| board | 0.1.0 in every file; an 895 says 0.1.6 of itself |
| configuration base | `0x030000` |
| size of the region | `0x1A0000`, as an 895 gives it over USB; from the base, it ends at `0x1D0000`, where the 880's area ends too [the 890's is inferred] |

A file read off a remote can have zeros after its end marker. They are not the
configuration's and are left out on opening (`arch10.without_padding`).

## The container

Cookie `TPTP`, end marker `DKDK`, and the 880's two-lane checksum. The constant at 0x08 is
`0x1700`, where the 880 has `0x1500`: it says which container a file is in. 22 addresses
follow, and the key table begins at 0x67 with `WLWL`.

| Slot | Holds | The 880's section |
| ---: | --- | ---: |
| 0 | `0A 0A`, skin, u32 version (13) | 1 |
| 1 | what the remote does first: eleven instructions | 9 |
| 2 | parameters, ten groups | 16 |
| 3 | u32 size and a zip archive with `MetaData.xml` | - |
| 4 | build date | 3 |
| 5 | events | 4 |
| 6 | commands, by device | 5 |
| 7, 8 | one zero; three zeros | - |
| 9 | screens | 6 |
| 10 | fonts | 7 |
| 11 | contexts | 10 |
| 12 | action lists | 11 |
| 13 | commands sent through the extender | - |
| 14 | drawing programs | 12 |
| 15 | timers | 13 |
| 16 | the memory's starting values | - |
| 17 | state variables | 14 |
| 18 | value maps | 15 |
| 19 | number senders, empty in every file | 17 |
| 20 | digit entries | 18 |
| 21 | empty | - |

There is no name table. What a device's variables are is told from what they do
(`arch10_reading._named`): the one that goes between off and on alone and waits is its power,
and the one most activities set is its input. On the files of the 880's family, which name
theirs, that gives the same name for all but one variable.

### What it does first

The 880 has one opening list. These have eleven instructions in slot 1, and the texts of the
screens they lead to say when each is for [inferred]: 1 is a normal start, 2 and 5 an update
in progress, 3 and 4 one that succeeded, 7 a code being learned, 9 a firmware upgrade; 6, 8
and 10 only begin. 0 is `75:4664`, whose meaning is not known. A build has all eleven as the
files do.

### Variables and their memory

A variable's record is: its width in bytes (1, or 2 for the digits being entered), its place
in memory, a u16 that is always 0, its highest value, a signed 64-bit number and a u32 mark,
both with the high byte first, and its changes. The number is -1, -2 and so on for the platform's variables, 0 for the location
and the activity, and for a device's the number the device has in its owner's account: it
is not taken over, and a build puts the device's place in the project there. The mark counts
up through a file; what it is for is not known, and a build gives each variable one.

The first 21 bytes of memory are the firmware's. Slot 16 has what the rest starts out as: a
u32 count, 1,020 on an 890 and 1,023 on an 895, and that many bytes [observed]. The last
twelve are six 16-bit numbers, 38, 38, 20, 20, 26 and 26, and the second group of parameters
has the place of each as 24 bits, where the 880 has the numbers themselves. Before them
stands `01` on an 890 and `E3 00 00 00` on an 895: not known what for, and copied.

### Drawing

Two instructions more than on the 880: `16` and an address draws a program and comes back,
`17` is the end of such a program. `04`, a text, points at its letters, where the 880's files
have them inside the program.

## Platform

Keys: the 890's codes are the 880's, the 895's the 885's, by the labels beside them. The
pictures are the 880's byte for byte but for two marks in the status bar, one for sending
infrared and one for the radio.

What differs from the 880's wiring (`scaffolds/harmony-890/platform/wiring.json`):

- no Remote Assistant in any file, so there is no setting for it;
- the drawing programs the firmware knows by number begin with the radio's mark;
- five screens for the states of an update stand before the firmware's notices;
- event `2E` is answered with `07:FFF2`, as `2D` is with `07:FFFA`;
- the watch over the battery asks a firmware variable first;
- a flag for a fresh start, and one that says whether the first screen is to be shown.

A build for the household of every file held, but the one behind an extender, was compared
with the file by name: the eleven starts, contexts, screens, timers, variables and events do
the same.

## The wireless extender

Instruction `6E n` hands entry `n` of slot 13 to the extender. An entry is:

| Offset | Holds |
| ---: | --- |
| 0 | 18 bytes, alike in every entry of a file; not known. **They may name the owner's network**: they are never shown, logged or put in a project |
| 18 | the entry's own address, 24 bits; the table points here |
| 21 | `01`, a u16, `00`, two u32: not known, the first perhaps a time in milliseconds |
| 33 | how many instructions follow, three bytes each |

The instructions are the 880's own, for the extender to run: `7D` device and command, `7C` a
wait on a device, `80` and up a change of a state the extender keeps. **The codes are not in
the file.** In the one file held with an extender, no device has infrared at all.

What Afterglow does with it:

- **Opening.** A device behind the extender opens with its name, its type, its commands by
  name and the keys and pages they are on. Each such command is marked as the extender's
  (`ir_signal.through_extender`), shown as "extender" in the editor, and the notes of the
  import say so. An entry no key, page or activity uses has no name and is counted there. A
  change of a state the extender keeps is counted as well: what it sends is not in the file.
- **Building.** The entries are **not kept**, and the build says what will not work. A
  command that is only missed is left out by name; a device left with none is named; a device
  that loses its power or its input, or a project with nothing left to send, is refused. The
  reasons for not copying the entries: each names a command and a state of a configuration
  that only the extender has, so a changed project would run something else under the same
  number, or start an activity by half; the state changes have no place in a project; and
  the first bytes would carry one owner's network into another's file.
- **Giving it codes.** Infrared codes from the library or learned, given to such a device,
  are sent by the remote itself like any other.

## Rules

`backends/harmony_880/arch10_rules.py` holds a build to the 880's rules, on the image laid out as the
880's, and to what every file has alike: eleven starts, none of which switches the remote
off; variables side by side in memory and none in the last bytes; starting values no higher
than a variable goes; parameters that lead to the numbers; the radio's event answered. These
are what the files have in common, not what the firmware checks: that has not been read.

## Writing

Off, and not tried by this project. What is known, from libconcord's source, the reads of
owners' remotes and Logitech's support pages:

- The remotes answer as `046D:C112` over HID and take commands of a small protocol of their
  own. A region is read or written by its number, 4 for the configuration, and no address is
  sent.
- libconcord has a write: start of an update of region 4 with its size, the data in packets,
  a checksum, and an end. Its changelog says reads and writes work on the 89x. The remote's
  checksum is asked for and not looked at, and nothing is read back.
- A read can repeat whole packets of 54 bytes, with nothing lost (harmony-explorations). A
  comparison after a write has to allow for that, and a backup has to be checked before it is
  relied on: the check when a file is opened finds it.
- libconcord leaves out the restart after a write. `usb.restart_after_write` in the profiles
  keeps Afterglow from asking for one.
- **There is a safe mode on the 890.** Logitech's page for the 720, 880 and 890 says to take
  the battery out, hold Off while putting it back, and connect the remote when it shows "Safe
  Mode Requested"; its software then installed the firmware again. The page does not name the
  895. It does not say that a configuration alone can be written from there.
- Not known: whether the remote erases first, whether it checks the image before it uses it,
  what it does after a write that was cut, and whether its safe mode answers libconcord and
  takes a configuration.

## Not known yet

- The firmware's own rules, its first bytes of memory from 18 to 20, and the byte or bytes
  before the six numbers.
- What `75:4664` does, and the mark of a variable.
- An extender's own configuration, and lights controlled by radio: no file held has any.
- An 890 with an extender: the file held is an 895's.
