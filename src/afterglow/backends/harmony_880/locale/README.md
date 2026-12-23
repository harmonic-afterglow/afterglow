# Translating the Harmony 880, 885, 880 Pro, 785 and 720

Every word a generated configuration of these remotes draws that is not a name from the
project is in `harmony-880.pot`: the menus' titles, System Options and setting the time,
the Remote Assistant's notes, Help's questions and answers, the clock's weekdays, the USB
and battery messages, and the firmware's own notices. Device, command and activity names
are drawn as typed. The pictures say nothing but what is on the thing they show, such as a DVD's mark.

To translate:

1. Copy `harmony-880.pot` to `<language>.po`, named by the gettext language code (`de.po`,
   `fr.po`, `nl.po`...).
2. Fill in the `msgstr` lines with Poedit, Weblate or any text editor, and set the
   `Language` header.
3. Put the file here. The language then appears in the app's Remote Settings, named in its
   own language, and a project set to it (its `settings.locale`, or a regional form of it:
   `pt_PT` finds `pt.po`) builds with it. Nothing else needs changing.

Each entry's `#.` comment says where the text is drawn and how much room it has. The screen
is 128 pixels wide, about 20 letters of a title. A text is broken between its words, and
after a hyphen it has, into as many lines as fit; a line break in the English (`\n`) is
Logitech's, and a translation may have its own. A build draws a text that is too long cut
short, or over what is beside it, and its log names the message, its width and its room:

    fr.po, weekday.0: 'dimanche' is 38 pixels wide and has room for 23

The room is tight for the clock (`weekday.*`, `clock.am`, `clock.pm`), the months, which
stand beside a key, and `page.of`. The 785 and the 720 have three rows of keys beside the
screen instead of four, so six months fit a page there, but a label has the same room: two
lines of 59 pixels. `favourites.button` and `favourites.exit` are drawn on those two alone,
and a build for another remote does not name them when they are too long.

Leave `{device}`, `{input}`, `{state}`, `{value}`, `{activity}`, `{name}` and `{number}` as
they are, in any order; a message whose fields do not fit is drawn in English.

The remote draws in Galmuri, which has Latin with accents, Romanian and Vietnamese
included, Greek and Cyrillic. A build with a character it lacks is refused, and says which
text and which character. A configuration holds at most 255 different characters, its
names' included.

Anything left empty, or marked fuzzy, stays English, so a partial translation still builds.
The weekdays of German, Italian and Dutch are Logitech's where a translation has none.
English is `en.po`: edit it to reword the English remote. After adding or changing a message
in `catalogue.py`, bring the template and `en.po` in step with
`python3 tools/harmony_880_pot.py`.

Read from Remote knows a configuration's language by these files: its words tell which one
it was built with, and Help's questions, in any language here, tell the inputs' names.

The English is Logitech's own, as its configurations have it.
