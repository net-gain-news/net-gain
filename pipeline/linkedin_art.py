"""
The picture on a LinkedIn post's link card, made from the episode's 1200x630 website art just before posting. It is only
uploaded to LinkedIn; the stored episode graphics are not touched, and the artwork and logo are not moved.

The website draws two marks over every episode picture with CSS, and the daily email builds the same two into its image
(net-gain-studio/includes/class-email-feed.php, thumb_with_length). LinkedIn gets one flat picture, so they are built in
here with the same geometry: a white play button with a Denim-blue triangle, 15% of the width, centred 41.1% of the way
down; and the length in a square white box with Denim-blue text, 2.2% in from the right, just above the wordmark strip.

LinkedIn asks for 1.91:1, 1200x627, on a link preview (linkedin.com/help/linkedin/answer/a566445). The website art is
1200x630, so three rows come off the bottom of the footer strip.
"""

import io
import os

from PIL import Image, ImageDraw, ImageFont

SOURCE_SIZE = (1200, 630)
SIZE = (1200, 627)

DENIM = (47, 83, 121)      # #2f5379, the website's button colour and the email's play triangle
WHITE = (255, 255, 255)

PLAY_DIAMETER = 0.15       # of the width (.ng-playbtn)
PLAY_CENTRE_Y = 0.411      # of the height: the middle of the picture between the top band and the wordmark strip
# The triangle of the website's play button, in its 100x100 drawing; its centroid is the disc's centre.
PLAY_TRIANGLE = ((36.14, 26.0), (36.14, 74.0), (77.71, 50.0))
_SUPERSAMPLE = 4

LENGTH_RIGHT = 0.022       # of the width (.ng-len)
LENGTH_BOTTOM = 0.225      # of the height
# Text size and padding as the email builds them (34, 18 and 12 px on a 1280 px wide picture).
LENGTH_TEXT = 34 / 1280
LENGTH_PAD = (18 / 1280, 12 / 1280)

_FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "IBMPlexMono-Medium.ttf")


def length_label(seconds):
    """The length as the website writes it: 4:27, or 1:02:03 for an hour or more; '' when it is not known."""
    try:
        seconds = int(seconds or 0)
    except (TypeError, ValueError):
        return ""
    if seconds <= 0:
        return ""
    hours, minutes, secs = seconds // 3600, (seconds % 3600) // 60, seconds % 60
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _draw_play_button(image):
    width, height = image.size
    diameter = round(width * PLAY_DIAMETER)
    left, top = round(width / 2 - diameter / 2), round(height * PLAY_CENTRE_Y - diameter / 2)
    # Drawn four times larger on a copy of that spot and shrunk back, so the edges are smooth.
    big = diameter * _SUPERSAMPLE
    patch = image.crop((left, top, left + diameter, top + diameter)).resize((big, big), Image.LANCZOS)
    draw = ImageDraw.Draw(patch)
    draw.ellipse((0, 0, big - 1, big - 1), fill=WHITE)
    draw.polygon([(x * big / 100, y * big / 100) for x, y in PLAY_TRIANGLE], fill=DENIM)
    image.paste(patch.resize((diameter, diameter), Image.LANCZOS), (left, top))


def _draw_length(image, label):
    width, height = image.size
    font = ImageFont.truetype(_FONT, round(width * LENGTH_TEXT))
    draw = ImageDraw.Draw(image)
    ink_left, ink_top, ink_right, ink_bottom = draw.textbbox((0, 0), label, font=font)
    pad_x, pad_y = (round(width * share) for share in LENGTH_PAD)
    box_width, box_height = ink_right - ink_left + 2 * pad_x, ink_bottom - ink_top + 2 * pad_y
    right = round(width * (1 - LENGTH_RIGHT))
    bottom = round(height * (1 - LENGTH_BOTTOM))
    draw.rectangle((right - box_width, bottom - box_height, right - 1, bottom - 1), fill=WHITE)
    draw.text((right - box_width + pad_x - ink_left, bottom - box_height + pad_y - ink_top), label, font=font, fill=DENIM)


def build_linkedin_image(art_bytes, seconds=None):
    """JPEG bytes for the card (LinkedIn does not take WebP, which the website art is stored as)."""
    image = Image.open(io.BytesIO(art_bytes)).convert("RGB")
    if image.size != SOURCE_SIZE:
        image = image.resize(SOURCE_SIZE, Image.LANCZOS)
    _draw_play_button(image)
    label = length_label(seconds)
    if label:
        _draw_length(image, label)
    image = image.crop((0, 0) + SIZE)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92, optimize=True)
    return out.getvalue()
