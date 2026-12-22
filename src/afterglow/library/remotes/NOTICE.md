# About the remote pictures

Each remote's `art.svg` is **Logitech's drawing of that remote**, cut out of its user guide
or getting-started guide. `art.json` says where from: `source.guide`, `source.page` and
`source.region`. `tools/remote_art.py` redraws it from that recipe, and it is what the
interface shows when you choose a remote or pick a key. The drawings include Logitech's
wordmark.

They are **not covered by this project's GPL-3.0 licence**. No permission to use them has
been granted by Logitech. If you are redistributing this project, or if Logitech asks,
these are the files to remove.

The Harmony 688's and 1000's are the exceptions, since we have no guide that draws them as
line art. The 688's is this project's own drawing, made by `afterglow-research/688-tools/art.py`. Its case and key
outlines are traced from a front render of the remote, a product image. Its words and
symbols are set by the tool and draw no wordmark. `art.json` names the render it was
traced from. The Harmony 676's and 670's, `art-676.svg` and `art-670.svg` in the same
folder, are drawn the same way by `afterglow-research/688-tools/art676.py` and
`art670.py` from front photographs: their cases traced, their keys shapes fitted to the
photographs', their words set by the tool. All three leave out the screen and the keys
around it, which no project binds. The Harmony 1000's is drawn by
`afterglow-research/1000-tools/art.py`, every part placed as measured on a front render of
the remote and squared up.

## Removing or replacing them

The rest of each folder - `profile.json`, and the key outlines and marks in `art.json` -
is this project's own work. Without `art.svg` the interface shows the remote's keys as a
plain grid instead of the picture. A drawing of your own can go in its place as long as the
keys sit where `art.json`'s outlines say they are.
