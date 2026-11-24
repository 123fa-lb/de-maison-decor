# KNOWN LIMITATIONS (v4)

## What is and is not proven

- **Dimension images: proven offline on real photos.** They are made entirely on your machine. The tests check the exact pixels that will be delivered for your 4-piece set (both photos), a clock and a platter, plus synthetic sets of 2–6 pieces.

  One difference from your server: the sandbox has no rembg, so it used the light-background cut-out. On your server rembg runs first. Its cut-out can differ slightly at the edges, and it may or may not split touching pieces the same way.
- **Infographic and Lifestyle protection: not proven with the real Gemini model.** Everything local is real: the plate, the alignment, the restoration and the checks. Gemini's answer is simulated.

  The open question is whether Gemini keeps the plate in place often enough. If it moves or re-draws the products, v4 does **not** hide it: the card shows "Products NOT verified", approval is blocked, and nothing is retried automatically. Please run the acceptance test in TEST_RESULTS.md §4.

## Dimension images

- **Professional, not photographic, depth line.** Breadth/depth is drawn as a receding diagonal from the front-left corner, like your clock reference, because one photo has no true depth axis. Length is drawn level below the product. It does not follow a perspective base.
- **Shadows.** rembg usually excludes soft shadows. The light-background cut-out removes neutral grey shadows, but a dark or coloured shadow may be counted as product and slightly extend a line.
- **Touching products.** They are split only when you listed more items than were detected, and only if the split gives exactly that count. The cut runs along the contact line. Where one product overlapped another in the photo, the hidden part cannot be recovered and the edge there is flat. Check the numbered preview, or use a photo with the pieces apart.
- **Many compact pieces** (for example 6 bowls) are rearranged into a 2-row grid when one row leaves no room for the labels. Products are moved only, never resized individually.
- **Busy backgrounds without rembg.** One Gemini request prepares a white-background version of the product, and the measurements are still drawn locally. That one request may slightly alter the product's look; switch it off with `DEMAISON_DIMENSION_GEMINI_PREP=0`.
- **Typed values.** Digits are printed as typed, with a decimal comma turned into a point. Values are not reformatted: "08" stays "08".
- The legacy Gemini dimension renderer (`DEMAISON_DIMENSION_RENDERER=gemini`) keeps all its v3 limitations.

## Product protection (Infographic, Lifestyle)

- **Arrangement uses the photo's view.** Products can be rotated and moved for each design, but the camera angle of your photo is kept. The "seen from slightly above" style of arrangement text is not applied to protected products.
- **Uncertain count = no rearranging.** When the count is not confirmed, the whole product group from the photo is kept as one block in its original arrangement. Correct protection with no guessing, but less variety.
- **Detail crops are chosen automatically**: the most textured areas of the real products, on different pieces first. They are genuine, but they may not be the feature a person would choose, and they include the photo's background around the product.
- **Re-drawn pieces.** When Gemini re-draws a piece, the original is pasted back. If Gemini's version was larger, traces can remain around it, and the card warns you to check the edges.
- **The extra-product check is a heuristic.** It finds copies with similar shape, size (0.6–1.4×), orientation and colours. A re-drawn look-alike at a very different angle can be missed.
- **Lifestyle with contents** (flowers, water, food) is not protected by the plate, because restoring the empty original would erase the contents. The v3 identity check still runs.
- **Colour harmonisation is limited to ±8%.** In a strongly coloured scene the original products can look slightly "studio-lit".
- **Close-up** is unchanged and not protected, as requested.

## Product count

- Counting is reliable on a plain light background with separated products, or when your multi-item list confirms the number. Photos with stacked products or a lifestyle background stay uncertain.

## Infographic designs

- The v3 limitations apply unchanged:
  - the compositions are instructions that Gemini follows approximately;
  - after 9 regenerations the cycle repeats;
  - spelling is not checked locally.

## Not run here (no network)

- `npm run build` and `npm run lint`. I used an esbuild bundle and eslint on `App.jsx`; both passed. eslint reports 2 pre-existing `no-undef` findings (`setInterval`/`clearInterval`) in `DeMaisonReport.jsx`, which v4 did not touch. They come from the minimal lint configuration used here, which does not list browser timer globals.
- rembg, a real Windows Pillow with Application Control, and real Gemini runs.
