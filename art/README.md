# Alphabet and number art

The alphabet (A–Z) and number (1–10) lessons use animated GIFs made from still hand drawings.
Every other lesson uses Sign with Robert GIFs from GIPHY (see `../lessons.json`).

## Sources

| Files | Drawings | Author | License |
| --- | --- | --- | --- |
| `source/A.svg` … `source/Z.*` | [Sign language A–Z](https://commons.wikimedia.org/wiki/File:Sign_language_A.svg) on Wikimedia Commons | wpclipart.com | Public domain |
| `source/1.jpg` … `source/9.jpg` | [Sign language 1–9](https://commons.wikimedia.org/wiki/File:Sign_language_1.jpg) on Wikimedia Commons | Snailsmakemehappy | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |

- O, P and S–Z are 500 px PNG renders of the Commons SVGs (Commons rate-limited the SVG downloads).
- There is no drawing for 10, so `number-10.gif` uses the A drawing (the thumbs-up handshape) with a shake.
- The J and Z drawings had their own motion arrows; those are erased and redrawn as an animated blue line.

`gifs/number-1.gif` … `gifs/number-9.gif` are adaptations of Snailsmakemehappy's drawings, so they are also
CC BY-SA 4.0. The app shows the credit on each demo.

## Rebuilding the GIFs

`makegifs.swift` builds all 36 GIFs (macOS, uses AppKit and ImageIO). From this folder:

```bash
swiftc -O makegifs.swift -o /tmp/makegifs && /tmp/makegifs source gifs
```

Pass keys to rebuild only some, for example `/tmp/makegifs source gifs letter-j number-10`.
Each GIF is 640×356: the character in a blue circle on the left, the hand on the right rising into place
and holding; J and Z trace their motion, and 10 shakes.
