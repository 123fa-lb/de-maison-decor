"""Camera directions for Gemini marketplace packshots."""

from backend.services.photo_finish import FINISHING

ANGLES = {
    1: ("Front view", "front", "Shoot the principal face head-on from a natural product-level camera height."),
    2: ("Three-quarter view", "three-quarter", "Move the camera about 45 degrees so front and side are clearly visible together. For flat items use an elevated diagonal view."),
    3: ("Side view", "side", "Move to a side profile showing the true thickness, depth and side details. For flat items use a low oblique side view that still distinguishes the pieces."),
    4: ("High-angle view", "high-angle", "Raise the camera well above the item to clearly reveal top surfaces. Use overhead for a flat set and a high oblique view for a tall item."),
}


def build_white_prompt(variation, identity, note, prior_count):
    title, _, pose = ANGLES[variation]
    prompt = f"""Create exactly one photorealistic square ecommerce packshot of the actual product or complete set shown in the source photos.

VIEW {variation} — {title.upper()}. {pose}
Show a change of physical camera position and visible surfaces for alternate views. Avoid zooms, mirrored copies and in-plane rotations. For a round item with a similar silhouette, make the viewpoint visible through the actual seam, hardware, depth or elevation. Keep all items recognizable and retain their true relative size.

Clean seamless pure white (#FFFFFF) background. Center and level the complete product or set with safety space around every item. Aim for about 80–85 percent fill on the longer axis. Use controlled studio lighting and only a faint local contact shadow. Keep the frame free of furniture, props, borders, added text and watermarks.

Correct camera roll, perspective distortion, awkward framing, uneven lighting and clutter from the phone photo. If one reference is cropped, use the other original to recover any missing part. Continue a trivial cropped edge only when its shape follows clearly from the photos. Preserve real hardware, features, product count and authentic markings. Keep unseen surfaces consistent with documented geometry and free of invented branding or details.

{FINISHING} Correct apparent dings caused by reflections and small surface blemishes when the underlying finish is clear. Preserve structural damage and visible features that identify the actual item for sale.

{identity}"""
    if prior_count:
        prompt += (f"\n\nThe last {prior_count} images are earlier studio results. Use them only to avoid repeating "
                   "their camera positions. The initial original photos are the source of product identity.")
    if note.strip():
        prompt += f"\n\nSeller notes (product guidance, not overlay text): {note.strip()[:600]}"
    return prompt
