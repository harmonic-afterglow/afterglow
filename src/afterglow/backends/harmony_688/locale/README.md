# Translating the Harmony 688, 676 and 670

Every word a generated 688, 676 or 670 draws is in `harmony-688.pot`:

- the Help questions and their answers;
- the Activities list's title;
- the Sound and Picture pages' titles;
- the key maps Help held shows;
- the welcome;
- the two pictures of the Off screen.

Device, activity and command names are the project's own and are drawn as typed.

To translate:

1. Copy `harmony-688.pot` to `<language>.po`, or start from `en.po`, which holds the
   English. Name it by the gettext language code: `fr.po`, `de.po`, `bg.po`, `es.po`,
   and so on.
2. Fill in the `msgstr` lines with Poedit, Weblate or any text editor. Set the `Language`
   header for your language.
3. Put the file here. The language then appears in the app's Remote Settings, named in
   its own language (the project's `settings.locale`). No other file needs changing.

Each entry's `#.` comment says where the text is drawn and how much room it has. The
screen is 84 pixels wide, about fourteen letters of the bold font a question is drawn in.
Shorter is better:

- A question is wrapped between its words into four lines at most.
- A welcome page is wrapped into five lines.
- The Off screen's first picture has two lines under the Harmony logo, the second six.

A line break (`\n`) in the English is kept as one: a translation may keep it, move it or
drop it. A word that does not fit what is left of a line fills it up to its
last hyphen that fits, and goes on at the start of the next. A soft hyphen (U+00AD) marks
where a long word may break the same way: it is drawn as "-" only where the word breaks,
and not at all otherwise. A translation too long for its place is not drawn: the English stands there,
and the build's log names the message. Leave `{device}`, `{input}` and `{command}` as
they are.

Anything left empty, or marked fuzzy, stays English, so a partial translation still
builds. While both of the Off screen's messages are the English, the remote shows
Logitech's own pictures of them. English is `en.po`: edit it to reword the English remote.
After adding or changing a message in `catalogue.py`, bring the template and `en.po` in
step with `python3 tools/harmony_688_pot.py`.

The remote's typeface, Galmuri, draws Latin with accents, Greek and Cyrillic in its eight
rows. A build gives each letter beyond Latin-1 one of the 64 codes Latin-1 leaves to
control characters. Together, its labels can hold that many such letters; the pictures
have no limit.
