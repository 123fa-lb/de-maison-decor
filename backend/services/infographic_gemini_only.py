"""Gemini-only infographic connector editing; never draws/erases pixels locally.

The existing Claude connector module is deliberately left unchanged. This opt-in
pipeline uses Gemini Vision for inspection and Gemini image editing for repair.
On unverifiable edits it returns the original and an explicit non-success status.
"""
import json
import os
from io import BytesIO
from PIL import Image

from backend.services.infographic_gemini_arrows import _ask_json, _jpeg_part, _types

LOG = '[MAISON GEMINI-ONLY]'


def _audit(client, image, model):
    prompt = '''You are a strict product infographic connector auditor. Examine each circular magnified product-detail inset and trace its connector to the main hero product. Verify the inset depicts the SAME visible physical feature at the endpoint, not just a nearby region. Count incorrect, missing, and ambiguous connections. Return JSON ONLY: {"detail_circles": 3, "correct_connectors": 0, "incorrect_connectors": 0, "missing_connectors": 0, "ambiguous_connectors": 0, "issues": ["short factual issue"]}. Never assume a connection is correct if unclear. If there are no circular detail insets, return detail_circles 0.'''
    data = _ask_json(client, model, [image], prompt, 'gemini-only audit')
    if not isinstance(data, dict):
        return None
    fields = ('detail_circles', 'correct_connectors', 'incorrect_connectors', 'missing_connectors', 'ambiguous_connectors')
    if any(type(data.get(k)) is not int or data[k] < 0 for k in fields):
        return None
    if data['detail_circles'] > 4 or data['correct_connectors'] > data['detail_circles']:
        return None
    if sum(data[k] for k in fields[1:]) != data['detail_circles']:
        return None
    return data


def _extract_image(response):
    candidates = getattr(response, 'candidates', None) or []
    for candidate in candidates:
        content = getattr(candidate, 'content', None)
        for part in (getattr(content, 'parts', None) or []):
            inline = getattr(part, 'inline_data', None)
            data = getattr(inline, 'data', None)
            if data:
                try:
                    img = Image.open(BytesIO(data))
                    img.load()
                    return img.convert('RGB')
                except Exception:
                    continue
    return None


def _edit(client, original, image_model, issues):
    types = _types()
    issue_text = '; '.join(str(x)[:160] for x in issues[:6]) if isinstance(issues, list) else 'connector mismatch'
    prompt = '''EDIT THE PROVIDED INFOGRAPHIC IMAGE, DO NOT GENERATE A NEW DESIGN. Repair ONLY incorrect, missing or ambiguous thin connector lines between circular detail insets and the matching visible feature on the large hero product. Every line must terminate at the exact same physical feature shown magnified in its own circle. Remove wrong lines without leaving ghosts. If an inset has no confidently identifiable corresponding feature, REMOVE its misleading connector rather than guessing. Preserve the original hero product, shape, color, patterns, premium warm photorealistic background, headline, typography, captions, circle photographs, their positions, footer and all other visual pixels as closely as possible. Do NOT create white backgrounds or panels. Do NOT alter product scale or fabricate features. Output exactly ONE fully edited image. Auditor findings: ''' + issue_text
    response = client.models.generate_content(
        model=image_model,
        contents=[types.Content(role='user', parts=[_jpeg_part(types, original), types.Part.from_text(text=prompt)])],
        config=types.GenerateContentConfig(response_modalities=['IMAGE', 'TEXT']),
    )
    return _extract_image(response)


def fix_infographic_arrows(client, image, vision_model='gemini-2.5-flash', image_model=None):
    """Return (PIL image, report). No OpenCV/Pillow connector drawing.

    Image editing costs Gemini tokens. At most two edits; return original if no
    candidate can be verified. The initial original may already have wrong lines;
    caller must check report.status before claiming success.
    """
    original = image.convert('RGB')
    image_model = image_model or os.getenv('GEMINI_IMAGE_MODEL', 'gemini-2.5-flash-image')
    try:
        before = _audit(client, original, vision_model)
        if before is None:
            return original, {'status': 'audit_unavailable', 'verified': False, 'engine': 'gemini_only'}
        n = before['detail_circles']
        if n == 0:
            return original, {'status': 'no_callouts', 'verified': False, 'engine': 'gemini_only'}
        if before['correct_connectors'] == n:
            return original, {'status': 'verified', 'verified': True, 'callouts': n, 'connected': n, 'engine': 'gemini_only', 'edits': 0}
        issues = before.get('issues') or ['Incorrect or missing connector(s)']
        for attempt in range(1, 3):
            edited = _edit(client, original, image_model, issues)
            if edited is None:
                break
            if edited.size != original.size:
                print(f'{LOG} rejected edit with changed dimensions', flush=True)
                issues = ['Preserve original canvas size and layout; ' + '; '.join(map(str, issues))[:300]]
                continue
            after = _audit(client, edited, vision_model)
            if after and after['detail_circles'] == n and after['correct_connectors'] == n:
                return edited, {'status': 'verified', 'verified': True, 'callouts': n, 'connected': n, 'engine': 'gemini_only', 'edits': attempt}
            issues = (after or {}).get('issues') or ['Connector mapping still unverified; preserve original design']
            print(f'{LOG} edit {attempt} not verified; refusing to mark success', flush=True)
        return original, {'status': 'unverified_original_retained', 'verified': False, 'callouts': n, 'connected': before['correct_connectors'], 'engine': 'gemini_only', 'edits_attempted': 2}
    except Exception as exc:
        print(f'{LOG} failed: {exc}', flush=True)
        return original, {'status': 'error', 'verified': False, 'engine': 'gemini_only', 'error': str(exc)[:160]}
