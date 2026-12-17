# KadrDeck artwork

The interlocking KD, orbital stroke, play symbol and eight letter outlines are original SVG paths. The lettering only appears in the logo. Inter and the existing Factory tokens still style the interface.

- Use `<KadrDeck />` for the static horizontal signature. `<KadrDeck reveal />` is reserved for the public header. Its highlight finishes at 980 ms. Reduced motion skips both effects.
- A collapsible rail can place `<KadrMark />` and `<Wordmark />` separately. The symbol has the accessible name KadrDeck. The visible lettering uses empty alt text to avoid repeating the name. Keep the symbol visible in both states.
- Use `public/favicon.svg` at small sizes. Its counter, triangle and serifs are drawn on a 16-unit grid. Windows uses that geometry up to 40 px and the detailed symbol from 48 px.

## Export

From the frontend directory, use Node to write a self-contained logo on transparency. The last argument selects the intended background. Light uses graphite letters on a light surface.

```sh
node scripts/brand-lockup.mjs stacked dark > KadrDeck.svg
node scripts/brand-lockup.mjs horizontal light > KadrDeck-horizontal-light.svg
```

After changing either symbol, regenerate `public/favicon.ico` with `node scripts/brand-icons.mjs`, then build the frontend. Set `CHROMIUM_PATH` to an installed Edge or Chrome executable to use that browser. The generator uses the existing Playwright dependency, entirely offline.

## Windows and integration

The compiled launcher, shortcut, Tk window and browser fallback share the same ICO. Keep the Factory executable, shortcut name, installation folder, ownership marker, application keys and launch arguments stable.

The parallel cinematic landing owns its own header and footer. When integrating that version, keep its navigation and place the animated signature in its header and the static one in its footer. Keep the profile and action labels of Workflow Studio separate from its brand button. Both the workflow rail and the standalone team prototype can use the split mark and wordmark.
