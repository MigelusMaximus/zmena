# Zmena brand

![Zmena](zmena/static/brand/zmena-wordmark.svg)

## Name
**Zmena** (Slovak/Czech: *change*). The app answers one question: *what's changing, and is it the change you want?*
That covers fitness trend, strength progression, weight trend and recovery versus baseline.

- Written **Zmena** in sentences and **zmena** (lowercase) in the wordmark.
- Pronounced *ZMEH-nah*.
- Tagline: **See what's changing.**
- Alternative line: *Training, recovery and food, in plain words.*

## Logo
A **Z whose final stroke turns upward into a rising line, ending in a data point**: change for the better, measured.

| File | Use |
|---|---|
| `zmena/static/brand/zmena-mark.svg` | app icon, favicon, avatar (minimum size 16 px) |
| `zmena/static/brand/zmena-wordmark.svg` | light backgrounds |
| `zmena/static/brand/zmena-wordmark-dark.svg` | dark backgrounds |

Leave clear space of at least ¼ of the mark's width around it. Don't recolour the Z,
add effects, or put the mark on a busy photo.

## Colour
| Role | Light | Dark |
|---|---|---|
| Zmena blue (brand, accent, links, active nav) | `#257de0` | `#338ced` |
| Ink | `#15171a` | `#f1f2f4` |
| Page | `#f4f5f7` | `#0d0e10` |
| Surface | `#ffffff` | `#17181b` |
| **Ink frame** (sidebar, Today and Plan heroes) | `#0f1318` | `#0f1318` sidebar, `#161b22` heroes |
| Blue on ink (labels, icons on ink surfaces) | `#6fb0ff` | `#6fb0ff` |

**The ink frame is the brand.** The sidebar and the two hero surfaces are ink in both themes, so Zmena looks
like Zmena whatever the theme. Heroes get one soft blue glow from the top-right corner, and nothing else.

The brand blue is the interface accent. **Inside charts, colour carries data only**: sports keep
their fixed slots, and status colours (good / warning / critical) always come with a label.
See the validated palette in `zmena/static/style.css`.

## Type
Two faces, each with one job:

- **Barlow Condensed** (600/700, SIL Open Font License, bundled in `zmena/static/fonts/`, never loaded from a CDN)
  is the **scoreboard voice**: page titles, section headings (uppercase, +0.03em), today's session title, and every key number
  (readiness, tiles, plan stats, shape scores). Numbers use tabular figures.
- **The system sans** (`system-ui`, Segoe UI on Windows) is for **everything you read**: body copy, labels, tables, and
  card titles. The wordmark stays in the system sans (weight 750, tight tracking).

Don't set sentences in Barlow Condensed, and don't set headline numbers in the system sans.

**Share cards** (1200×630, always the ink surface) follow the same rules, with one exception: the weekly card's verdict is
a poster headline, so that one short sentence may be Barlow Condensed. The font is embedded in the image, because an SVG drawn
as an image can't load web fonts. Every card carries the wordmark and "free and local · see what's changing", and public
copies are made from the demo athlete only.

## Layout
Every page follows the Library's rules (Design v3):

- **One hero per page.** An ink surface carries the page's headline in Barlow Condensed, one line of context, and 3–4
  headline numbers. The glow and the faint line art take the topic's colour: running is blue, strength orange,
  breathwork teal, recovery violet, nutrition green, and hybrid blends blue into orange.
- **Identity is colour plus a glyph.** A session always shows its sport badge, never a bare coloured dot.
- **Short blocks, detail one click away.** Lead with the key prescription; warm-ups, methods and settings fold away.
- **No empty boxes.** Draw a chart only when it has data, and say once, in words, what's missing.

## Motion
Motion marks progress; it never decorates. Everyday motion is small: rings fill, meters grow, pages rise 8 px.

The **progress check** is the one place Zmena gets theatrical, like a year-in-review story, but it stays minimal: ink
background, one idea per slide, and one big number in Barlow Condensed.

- **The sting** (about 2.3 s), in this order:
  1. The logo draws itself: the tile's outline traces and fills, the Z strokes on, and the dot pops.
  2. A light sweep crosses the tile, and the mark settles up into place.
  3. The period title rises letter by letter, 45 ms apart, each letter coming out of a slight blur and tilt.
- **Big numbers punch in**: they scale up from 0.6 out of a blur with a small overshoot.
- **Numbers count up** with ease-out (fast, then settling), never linearly. **Lines draw themselves** left to right, and the
  last point pops. The **hexagon morphs** from then to now, and the axis that grew most turns green.
- **Rhythm**: 5–6 s per slide, with a progress bar per slide. You can always pause (hold, or Space) and go back (tap left).
- **Reduced motion**: every animation is off and final values show at once; nothing advances by itself.
- **Tone**: celebrate what happened and don't invent what didn't. A quiet month gets "lighter block", never a red arrow.

## Voice
Zmena talks like a good coach who also read the research.

- **Answer first.** "Keep it aerobic today", not "Your TSB is +2".
- **Plain words, science one tap away.** Say "Fitness", and keep "CTL, 42-day EWMA" in the tooltip.
- **Honest.** When Garmin and the science disagree, show both and explain why.
- **Encouraging, never preachy.** "Fitness down 20% in 4 weeks. A small, steady increase reverses this."
- **No hype, no exclamation marks, no streak shaming.**
