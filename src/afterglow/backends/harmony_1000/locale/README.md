# Translating the Harmony 1000

Every word a generated Harmony 1000 draws that is not a name from the project - the device
list's title, the page counter, the power-off notice, Options and Remote Settings and their
screens, the USB and battery notices - is in `harmony-1000.pot`. Device, command and
activity names are drawn as typed.

To translate:

1. Copy `harmony-1000.pot` to `<language>.po`, named by the gettext language code (`pt.po`,
   `de.po`, `fr.po`...).
2. Fill in the `msgstr` lines with Poedit, Weblate or any text editor, and set the
   `Language` header.
3. Put the file here. The language then appears in the app's Remote Settings, and a
   project whose `settings.locale` is that code (or a regional form of it: `pt_PT` finds
   `pt.po`) builds with it; nothing else needs changing.

Each entry's `#.` comment says where the text is drawn and roughly how much room it has. The
screen is 320 pixels wide, and the remote draws in PrimaSans BT, from its firmware, which
has the Latin of the European languages (Romanian with the cedilla forms ş ţ, not the comma
forms ș ț) and the Cyrillic of Russian, Ukrainian, Belarusian, Serbian, Macedonian and
Bulgarian, but no Greek: a character it lacks is drawn as a box, and a build says so. A
notice may use more or fewer lines than the English; a line break is `\n`. In the page
counter keep `%#` (this page) and `%$` (how many).

Anything left empty, or marked fuzzy, stays English, so a partial translation still builds.
English is `en.po`: edit it to reword the English remote. After adding or changing a message
in `catalogue.py`, bring the template and `en.po` in step with
`python3 tools/harmony_1000_pot.py`.

Not in the template: `Rec`, `Slow` and the letters under the digits, which are in the
toolkit's pictures (a theme can replace those), and what the firmware shows by itself
before a configuration runs.

`pt.po` is Portuguese (Portugal), the language of the configuration the scaffold was made
from.

The English is Logitech's own, as its server wrote it in an English configuration: the
same words, capitals and forced line breaks (`\n`).
