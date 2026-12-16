"""Score bands and small presentation helpers for 0–16 outcome scores."""


MAX_SCORE = 16
DISCREPANCY_THRESHOLD = 3  # peak − avg gap that triggers a review flag

BANDS = [
    (16, 16, 'Extending',             'band-beyond'),
    (13, 15, 'Mastery',               'band-well-above'),
    (10, 12, 'Proficient',            'band-above'),
    ( 7,  9, 'Competent',             'band-standard'),
    ( 4,  6, 'Developing',            'band-working'),
    ( 1,  3, 'Emerging',              'band-limited'),
]


def score_band(score):
    """Return (label, css_class) for a score of 0–16. 0 returns (None, 'band-none')."""
    if not score:
        return None, 'band-none'
    for lo, hi, label, css in BANDS:
        if lo <= score <= hi:
            return label, css
    return None, 'band-none'


def sparkline_svg(scores, width=90, height=28, max_val=MAX_SCORE):
    """Return an inline SVG polyline for a list of numeric scores."""
    if len(scores) < 2:
        return ''
    n = len(scores)
    pts = []
    for i, s in enumerate(scores):
        x = 2 + i * (width - 4) / (n - 1)
        y = (height - 3) - (min(s, max_val) / max_val) * (height - 6)
        pts.append(f"{x:.1f},{y:.1f}")
    points_str = ' '.join(pts)
    last = scores[-1]
    prev = scores[-2]
    colour = '#27ae60' if last >= prev else '#e74c3c' if last < prev else '#3498db'
    return (
        f'<svg width="{width}" height="{height}" '
        f'style="display:inline-block;vertical-align:middle" '
        f'xmlns="http://www.w3.org/2000/svg">'
        f'<polyline points="{points_str}" fill="none" stroke="{colour}" '
        f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
        f'</svg>'
    )
