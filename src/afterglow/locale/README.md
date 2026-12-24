# Translating Afterglow's window

The words of the program on the computer - its menus, pages, questions and problem texts -
are in `afterglow.pot`. What a remote draws is translated apart from this, per remote, in
`backends/*/locale`.

To translate:

1. Copy `afterglow.pot` to `<language>.po`, named by the gettext language code (`bg.po`,
   `de.po`, `pt_BR.po`...).
2. Fill in the `msgstr` lines with Poedit, Weblate or any text editor, and set the `Language`
   and `Plural-Forms` headers (Poedit does both).
3. To see it, put the file in a folder named `Translations` in `Documents/Afterglow`, start
   Afterglow, and choose the language under Settings > Window Language... - the entry is
   there once there is a translation. A file there is used before one that came with
   Afterglow. Start Afterglow again after each change.
4. To have it ship, send the file, or put it here. Nothing else needs changing.

What to keep:

- `{device}`, `{n}` and the like are filled in by Afterglow. Keep each one as it is
  written; they may go anywhere in the sentence. A translation that lacks one, or has
  another, is not used.
- A line break is `\n`, and `<b>` and other tags stay.
- A text with two forms in the template is about a number, `{n}`. Give it as many forms as
  your language has.
- Command, input and button names, and the names of protocols and files, are not here: they
  are the same in every language, as on the remote. Where a text names a page or a button
  of the window ("on its Timing page"), use the words you gave that page.

`#.` says where a text is shown when that is not plain, `#:` which source files it is in.
Anything left empty, or marked fuzzy, stays English, so a partial translation works. The
Yes, Cancel and Save buttons are Qt's, and are in your language where Qt has it.

There is no `en.po`: the English is in the source, marked as `afterglow/i18n.py` explains.
After changing a text there, bring the template in step with `python3 tools/window_pot.py`;
Poedit brings an older `.po` in step with a newer template (Translation > Update from POT
File).
