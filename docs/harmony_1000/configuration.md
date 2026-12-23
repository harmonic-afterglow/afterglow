# Harmony 1000 configuration (`Config.EzHex`)

The Harmony 1000 / 1000i (skins 49, 52, 53; arch 11) runs QNX with an IBM J9 Java UI. Its
configuration (region 4) is a **jar**: Logitech's UI toolkit plus the user's setup as
Java-serialised objects of that toolkit. The remote stores it as
`/usr/appl/config/Config.EzHex` and runs it with `rcsCore.jar`:

```
j9 ... com.logitech.harmony.remoteuitoolkit.main.Main /usr/appl/config/Config.EzHex
```

Code: `backends/harmony_1000/` (`jser.py` the serialisation, `config.py` the jar). How a
build writes one: [generating.md](generating.md); how its text is laid out: [text.md](text.md).

## Contents

| Entry | What |
|---|---|
| `META-INF/MANIFEST.MF` | `Architecture: 11`, `Protocol: 11`, `Skin`, `Firmware`, `Flash` (`0x01:0x49`), `MemoryModel` (`64 MB Cognac`), `BuildDate` |
| `com/logitech/harmony/remoteuitoolkit/**.class` | the toolkit (256 classes, Java 1.4 bytecode); the same in every configuration |
| `data/userconfiguration.bin` | a serialised `context.Context`: global bindings, state variables, image and sound name tables, the first action |
| `data/menu/<screen>.bin` | one serialised `menu.model.MenuImp` per screen, loaded when shown; a screen name may contain `/` |
| `data/SsIr.bin` | the IR store, the Harmony 1100's format ([ssir.md](../harmony_pk/ssir.md)) |
| `data/SsRf.bin`, `data/RamInitialise.bin` | the Z-Wave RF store and its RAM initialiser |
| `image/themes/HarmonyDefault/...`, `sound/themes/HarmonyDefault/...`, `launch.png` | the theme |

The jar has no folder entries. It must not: the remote takes every entry under `data/menu/`
for a screen.

## What the remote checks

There is no magic number, signature or checksum in the file.

1. The region write's own transfer checksum (`calcUpdateChecksum`), as for every region.
2. `client_mgr` stores the file, then runs `unzip -ojqq <file> data/SsIr.bin data/SsRf.bin
   -d extracted` and `unzip -oqq <file> sound/* -d extracted`. A file that is not a zip, or
   lacks either store or any `sound/` file, fails the write. (Logitech's factory configuration
   carries an empty `sound/DeleteMe` for this.)
3. `rcsCore` loads `context.Main` from the jar, which deserialises `data/userconfiguration.bin`.
   Each serialised class descriptor must match the toolkit class exactly (name,
   `serialVersionUID`, fields) or Java throws and the remote shows an error screen; the trace
   goes to `/fs/etfs/logs/appl.log`. Nothing reads the manifest.

`Configuration.problems()` checks the second and third. `Configuration.damage()` checks all of
it before a write: that the jar is whole, that every screen and the setup can be read, and
that every toolkit class they or other classes use is in the jar (those under `core/` and
`main/` are the firmware's).

## If a written configuration does not work

**Learnt from the remote's own firmware (5.0) in an emulator, not on a real 1000**
(`afterglow-research/cognac-emu`). Its timing is the emulator's, and it has no boot loader.

A write is not undone by itself: `client_mgr` deletes the old configuration before it stores
the new one, and checks neither its contents nor the free space first. So keep the backup the
Flash tab takes before a write, and a copy of it elsewhere.

| What is wrong | What the write says | The remote afterwards |
|---|---|---|
| the file is cut short, or no zip | fails at the last step | its start-up picture, also after a restart |
| no `data/SsIr.bin` | fails at the last step | start-up picture; after a restart its screens work and send nothing |
| nothing under `sound/` | fails at the last step | start-up picture; normal after a restart |
| screens or setup that cannot be read | success | a clock that never ends |
| toolkit classes missing | success | start-up picture |
| the upload was interrupted | fails while sending | start-up picture; every write is refused until a restart, then the old configuration is back, whole |

Afterglow refuses the first five before anything is sent (`damage()`), whoever made the file.

What brings the remote back depends on where the write stopped (the profile's
`write_stopped`, which the app shows):

1. **At the last step ("Finishing"): write a good configuration at once, without a restart.**
   The old one is gone, and the remote still takes a write.
2. **While sending: restart the remote first,** then write again.
3. **Otherwise Safe Mode.** It is an image of its own (region 1) that never starts the Java
   interface, and it took a good configuration in every case tried. Afterwards the remote
   asks for its touch calibration: four corners, then the middle. It is entered by
   holding Off while the battery goes in, until the screen says "Safe Mode" (an owner's
   word: the boot loader, which looks at the key, is in no firmware file). Entering it
   deletes the calibration, so the remote asks for one even if nothing was written.

A remote left without `data/SsIr.bin` answers no question about its infrared store, and a
libconcord that asks one waits for two minutes and gives up.

## Serialisation

Standard Java object serialisation, stream protocol 2 (`AC ED 00 05`). The toolkit's classes
are mostly `Externalizable` or have their own `writeObject`, so an object is its descriptor
followed by a class-specific run of raw data and objects; the order is the order the class's
`readExternal`/`readObject` reads it. `jser.py` keeps descriptors, handles (back-references)
and raw-data runs, so reading and writing a stream gives the same bytes: it does for all 288
streams of a real configuration and for a stream from the Java runtime
(`tests/fixtures/java-serialisation`).

## Actions

An `action.Action` is `(instruction, target, operands)`, written as two ints and an
`Object[]`. The target is a subsystem (`context.Main` registers them):

| Target | Subsystem | Instructions |
|---|---|---|
| 0 | Menu | 0 changeMenu(name), 1 setPage, 2 deltaPage, 3 pushMenu, 4 popMenu, 5 drawMenu, 6 selectItem, 7 setField, 8 displayPopup, 9 dismissPopup, 10 switchScreen, 11 savePressedButton, 12 releasePressedButton, 13 unbufferedChangeMenu |
| 2 | Command | 0 startConfiguration, 1 eventProcessingFinished |
| 3 | Decoder | 0 processValue, 1 doAction |
| 4 | DeviceController | 0 forwardAction |
| 6 | Infrared | 0 send(device, sequence), 1 delay(device, n), 2 flush, 3 stop |
| 7 | InfraredCapture | 0 start |
| 8 | Logging | 0 writeWordValue, 1 writeFromState, 2 doAction |
| 9 | Lookup | 0 lookupFromState(table, state), 1 lookupAccumulator |
| 10 | Numeric | 0 sendFromAccumulator, 1 sendNumericInstruction |
| 11 | Processor | 1 setAccumulator, 2 mathExpr, 3 setCurrentMode(activity), 4 reenterCurrentMode, 5 pushBinding, 6 removeBinding, 7 setPowerManagementBinding, 8 noop, 9 beep(sound), 10 componentControl, 11 changeLightMode |
| 12 | Ram | 0 setToByteConstant, 1 setFromByteConstant, 2 setFromWordConstant |
| 13 | RF | 0 sendRF |
| 14 | State | 0 increment, 1 decrement, 2 setToConstant, 3 setFromConstant, 4 forceNextStateTransition, 5 setField, 6 setValue, 7 forceValue, 8 evaluate |
| 15 | TimedAction | 0 queue, 1 cancel, 2 cancelAll |
| 16 | Zwave | 0 executeOperation, 2 setNodeIdToConstant, 3 getNodeIdList |
| 17 | ActionList | 0 performAction |
| 18 | Field | 0 handleEvent, 1 registerField, 2 unregisterField, 3 evaluate |
| 19 | Event | 0 processEvent |
| 20 | SystemProperties | 0 setProperty |
| 21 | Environment | 0 changeLightMode, 1 setAwake |

`Infrared.send(d, s)` plays sequence `s` of device `d` in `SsIr.bin`.

## Events and bindings

A `binding.Binding` pairs a `dispatcher.Event` (a name, and a value object or null) with an
action. Hard keys raise `ButtonClick_<key>`, `ButtonShort_<key>` and `ButtonLong_<key>`;
the screen's corner keys `Virtual_ButtonClick_<Device|Help|Menu|Guide|Info|Exit|ArrowLeft|
ArrowRight>`; activity changes `Virtual_CurrentMode_<Enter|Leave|Reenter>`; the hardware
`CradleStatus`, `UsbMonitorStatus`, `LearnIRStatus`, `BatteryMeterStatus`, `PowerStatus`,
`TiltSensorStatus`, `MotionSensorStatus`, `TouchScreenActivated` and the `Zwave*` events.

## Where a setup lives

- `userconfiguration.bin`: the global binding stack (`m_firstAction` pushes it), one
  `state.StateVariable` per device power or input state whose transitions (`"name::from::to"`)
  send the IR that changes it, and the image (by index) and sound name tables.
- `data/menu/SelectActivity_DummyDefaultLocation.bin`: the activity list. Each activity
  button runs `Processor.setCurrentMode(<base.Activity>)`; an `Activity` has startup, leave
  and re-enter actions and its own bindings (the hard keys, its device list, its help).
- The other screens: each activity's command pages (`<activity>_Default`), its help
  (`<activity>_Synchronize_StepN_<device>_<command>.<Main|Confirmation|Working|NowWorking>`)
  and assistant prompts (`<activity>_HarmonyAssistant_*`), each device's command pages
  (`Device_<device>_default`) and device lists (`SelectDevice_<activity>`), the settings and
  slideshow screens, and a tutorial in five languages (`<enu|deu|esp|fra|ptg>_tutorial_N`).
- A screen's items have absolute positions and sizes. Their text is laid out by whoever built
  the configuration: each label carries its lines and each line's position, in "PrimaSans BT"
  (on the remote: `photon/font_repository/tt2001m_.ttf`, bold `tt2003m_.ttf`).
