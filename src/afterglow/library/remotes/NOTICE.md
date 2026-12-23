# About the remote pictures

Each remote's `art.svg` is **Logitech's drawing of that remote**, cut out of its user guide
or getting-started guide. `art.json` says where from: `source.guide`, `source.page` and
`source.region`. `tools/remote_art.py` redraws it from that recipe, and it is what the
interface shows when you choose a remote or pick a key. The drawings include Logitech's
wordmark.

They are **not covered by this project's GPL-3.0 licence**. No permission to use them has
been granted by Logitech. If you are redistributing this project, or if Logitech asks,
these are the files to remove.

The Harmony 688's, 720's, 785's, 880's, 885's, 880 Pro's and 1000's are the exceptions,
since we have no guide that draws them as line art. The 688's is this
project's own drawing, made by `afterglow-research/688-tools/art.py`. Its case and key
outlines are traced from a front render of the remote, a product image. Its words and
symbols are set by the tool and draw no wordmark. `art.json` names the render it was
traced from. The Harmony 676's and 670's, `art-676.svg` and `art-670.svg` in the same
folder, are drawn the same way by `afterglow-research/688-tools/art676.py` and
`art670.py` from front photographs: their cases traced, their keys shapes fitted to the
photographs', their words set by the tool. All three leave out the screen and the keys
around it, which no project binds. The Harmony 1000's is drawn by
`afterglow-research/1000-tools/art.py`, every part placed as measured on a front render of
the remote and squared up.

The Harmony 720's, 785's, 880's, 885's and 880 Pro's come from Danny Bloemendaal's
[harmony-explorations](https://github.com/dannybloe/harmony-explorations), since we hold no
guide that draws them. That project measured each off a product photograph.
`tools/harmony_880_art.py` writes them out for the interface, with the printing as outlines
of Noto Sans (SIL Open Font License). They draw no wordmark and are under that project's
licence:

> MIT License
>
> Copyright (c) 2026 Danny Bloemendaal
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## Removing or replacing them

The rest of each folder - `profile.json`, and the key outlines and marks in `art.json` -
is this project's own work. Without `art.svg` the interface shows the remote's keys as a
plain grid instead of the picture. A drawing of your own can go in its place as long as the
keys sit where `art.json`'s outlines say they are.
