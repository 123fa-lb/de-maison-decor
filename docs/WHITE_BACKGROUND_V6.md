# White Background V6: how it works, and why

## 1. Marketplace guidance (research, December 2026)

### Google Merchant Center (official pages, read directly)

- **Image link** [`image_link`]: https://support.google.com/merchants/answer/6324350
  - Main image: an accurate picture of the product.
  - Prefer a solid white or light background.
  - The product should fill **75–90%** of the image.
  - No watermarks, promotional text or borders.
  - Minimum size rises to **500 × 500 px from 31 January 2027**; 1500 × 1500 px is recommended.
  - Images created or edited with generative AI must keep their **IPTC `DigitalSourceType`** metadata.
- **Additional image link** [`additional_image_link`]: https://support.google.com/merchants/answer/6324370
  - Up to 10 more images, for example different angles of the product.
- **Image best practices**: https://support.google.com/merchants/answer/18353357
  - Show the "complete silhouette" of the product.
  - The product should fill "75% to 90% of the frame".

### Amazon (secondary sources only)

Amazon's own Seller Central image pages, Help G1881 "Product image requirements", require a seller login. No text could be fetched from them, so these rules are cited from widely used secondary summaries. **Please confirm them in your own Seller Central account.**

- Main image:
  - pure white background (RGB 255, 255, 255);
  - the product fills about **85%** of the frame;
  - the whole product is shown, not cut off;
  - no text, logos, borders or watermarks;
  - only what is included in the sale;
  - longest side **≥ 1000 px**, so that zoom works (1600 px or more recommended).
- Additional images may show other angles, details and context.
- Secondary sources:
  - Jungle Scout, Amazon product image requirements guide;
  - Helium 10, Amazon image requirements;
  - Seller Labs, Amazon product photography guidelines.

### What the pipeline does about it

| Rule | Implementation |
|---|---|
| Pure white background | 2000 × 2000 canvas of RGB 255, with a faint contact shadow only. |
| Fill 85% (inside Google's 75–90%) | `white_pipeline.FILL = 0.85`, measured on the longest side. |
| Complete product, never cut off | A photo whose product touches the frame edge is not used. With a second, complete photo, that photo is used. If both are cut off, the client sees: *"The product is cut off in this photo. Please upload a photo that shows the whole product with some space around it."* |
| Different angles for additional images | Images 2–4 must be genuinely different camera views (see §2). |
| ≥ 1000 px, zoomable | The output is 2000 px. Sources needing more than 2.2× upscaling are delivered with a *review* status. |
| No text, borders or watermarks | Nothing is drawn on the image. |
| AI-image metadata (Google) | The extra views are computed geometrically from the real photo, not by a generative model. If you later enable a GPU mesh engine (Hunyuan3D/SF3D, which *are* trained models), consider writing IPTC `DigitalSourceType = trainedAlgorithmicMedia` for those views. This is **not implemented** yet; see KNOWN_LIMITATIONS. |

## 2. The four White images

| # | Source | Mode header |
|---|---|---|
| 1 | The first complete uploaded photo, cleaned, on white | `photo-front` |
| 2 | The second uploaded photo, if it shows a genuinely different side | `photo-second` |
| next | Camera views from the self-hosted renderer, in the order three-quarter → side → high angle | `view-three-quarter`, `view-side`, `view-high-angle` |

**A view counts as new only if it is not the same picture.** Every candidate is compared with the real photo as it is, mirrored, and rotated by 90/180/270°, after normalising scale (so a zoom or crop does not help). It is refused when the outline overlap is ≥ 0.95 **and** the shading correlation is ≥ 0.90.

The renderer refuses on its own side as well:
- products that are not turned (rotationally symmetric) shapes;
- views where more than 8% of the visible surface would have to be guessed;
- views that run off the frame.

Every refusal becomes one sentence for the client, for example: *"To add a side view of this product, please upload a second photo taken from the side."*

## 3. Phone photos

All of this runs locally, on Render or on your PC.

| Problem | Handling |
|---|---|
| Cluttered background | Cut-out by rembg `isnet-general-use` on the renderer PC (when connected), otherwise u2netp on Render. Thin debris the cut-out glued to the product (cables, string, table edges) is removed: parts thinner than 1.2% of the product's size that are long and thin. Real stems and handles are kept. A one-sided bump on a turned product is ignored by the renderer. |
| Tilted phone | The axis is measured from the outline and refined by mirror symmetry. The photo is levelled only when the product becomes clearly more symmetric, so asymmetric products keep their pose. |
| Mild perspective (camera above) | The renderer measures the camera height from the elliptical rims of the base. A shadow under the foot is detected and ignored. |
| Uneven light (one side darker) | A smooth light fall-off is fitted **on the dominant material only**. It is corrected only when it clearly explains the brightness change, at most about 10 L units. Two-material products (dark handles, bright bowls) are never relit. |
| Dust, spots, fingerprints, small scratches, light-induced "dents" | The shared `photo_finish.clean_incidental_specks` routine (minor_scratches on). It removes small isolated marks that differ from their surroundings and keeps real lines, engravings and texture. |
| Branding, colour, finish, components | The real photo pixels are used, for image 1 and for every surface of the generated views the photo saw. Generated views are colour-matched to the photo (Lab median, clamp ±18). |

## 4. Zero Gemini

- `backend/services/white_pipeline.py`, `view_renderer_client.py` and `renderer/` import no Gemini client.
- The `/api/studio/white` route records `provider_calls=[]`.
- The tests (`backend/tests/test_white_pipeline.py`):
  - make `gemini_client.connect` **and** `google.genai.Client` fail the test if they are touched;
  - run all four variations twice, normal and *Regenerate*, with renderer success, renderer refusal, a mirrored fake view and the renderer offline.
- The same check ran in the real Studio session (see TEST_RESULTS.md): the Gemini call log stayed empty for every White image.

## 5. Close-up (unchanged provider: Gemini)

- Set detection is automatic. When the local piece count is not sure, the Gemini analysis call always includes the set check, so the client never needs a switch. The check now names overlapping or stacked pieces.
- Sets use the tight grouped composition of your cutlery references: 3–4 pieces in parallel diagonals, heads and handles, handles running out of frame, light backdrop, real finish (bronze, silver, wood).
- A single product still focuses on its most distinctive real feature.
