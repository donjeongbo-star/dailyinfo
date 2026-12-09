"""인스타그램 카드뉴스 (1080x1350, 4:5) — 저장·공유가 잘 되는 패턴으로 설계.

원칙 (조회수·저장 잘 나오는 카드뉴스에서 공통으로 보이는 것)
  · 8~10장, 한 장에 포인트 하나, 장당 40단어 이내
  · 1장(표지): 굵고 큰 글씨 8단어 이내 + 궁금증만 열고 답은 안 줌
  · 2장: 넘기지 않은 사람에게 다시 노출될 수 있어 그 자체로 후킹이 되게
  · 마지막 장: 저장·공유 유도 ("부모님께 보내기")
  · 같은 색·글꼴·여백으로 계정 인지도

슬라이드 형식 (writer 가 JSON 으로 줌, type 이 없으면 자동 추론)
  {"type": "cover",   "badge": "D-36 마감", "title": "...", "sub": "..."}
  {"type": "hook",    "title": "...", "items": ["...", "..."]}        # 2장: '혹시 우리 집도?'
  {"type": "point",   "title": "...", "body": "..."}
  {"type": "number",  "label": "...", "big": "295,200원", "body": "..."}
  {"type": "table",   "title": "...", "rows": [["1인", "295,200원"], ...], "note": "..."}
  {"type": "warning", "title": "...", "body": "..."}
  {"type": "check",   "title": "...", "items": ["...", "..."]}
  {"type": "cta",     "title": "...", "body": "..."}
  본문 안의 **강조** 는 노란 형광펜으로 칠해짐
"""
from __future__ import annotations

import glob
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350
M = 96                                    # 좌우 여백
INK = (17, 17, 17)
SUB = (88, 88, 88)
PAPER = (255, 253, 247)
YELLOW = (255, 212, 0)
MARK = (255, 228, 92)
RED = (229, 57, 53)
NAVY = (22, 33, 62)

_FONTS = {
    "black": ["NotoSansCJK-Black.ttc", "NotoSansCJK-Bold.ttc", "NanumGothicExtraBold.ttf", "malgunbd.ttf"],
    "bold": ["NotoSansCJK-Bold.ttc", "NotoSansCJK-Black.ttc", "NanumGothicBold.ttf", "malgunbd.ttf"],
    "medium": ["NotoSansCJK-Medium.ttc", "NotoSansCJK-Regular.ttc", "NanumGothic.ttf", "malgun.ttf"],
}
_cache: dict = {}
_NAV = [True]  # False = 블로그용 (진행바·'넘겨보기' 없음)


def _find(name: str) -> str | None:
    for root in ("/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"), "C:/Windows/Fonts"):
        hits = glob.glob(f"{root}/**/{name}", recursive=True)
        if hits:
            return hits[0]
    return None


def F(weight: str, size: int) -> ImageFont.FreeTypeFont:
    key = (weight, size)
    if key in _cache:
        return _cache[key]
    env = os.environ.get("FONT_PATH")
    paths = ([env] if env else []) + [p for n in _FONTS[weight] if (p := _find(n))]
    if not paths:
        paths = glob.glob("/usr/share/fonts/**/*CJK*", recursive=True)
    if not paths:
        raise RuntimeError("한글 폰트 없음: fonts-noto-cjk / fonts-noto-cjk-extra 설치 또는 FONT_PATH 설정")
    p = paths[0]
    try:
        f = ImageFont.truetype(p, size, index=1 if p.endswith(".ttc") else 0)  # ttc 1번 = KR
    except OSError:
        f = ImageFont.truetype(p, size)
    _cache[key] = f
    return f


# ---------------------------------------------------------------- 글자 배치 (**강조** 지원)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2300-\u23FF\uFE0F\u200D]")


def _tokens(text: str) -> list[tuple[str, bool]]:
    text = _EMOJI.sub("", str(text or "")).strip()  # 폰트에 없는 이모지는 네모로 깨지므로 제거
    out, hi = [], False
    for part in re.split(r"(\*\*)", str(text or "")):
        if part == "**":
            hi = not hi
        elif part:
            out.append((part, hi))
    return out


def _wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[list[tuple[str, bool]]]:
    """줄 목록. 각 줄 = [(글자들, 강조여부)]. 한국어는 어절 단위, 너무 길면 글자 단위."""
    lines: list[list[tuple[str, bool]]] = []
    for para in str(text or "").split("\n"):
        line: list[tuple[str, bool]] = []
        width = 0.0
        words: list[tuple[str, bool]] = []
        for seg, hi in _tokens(para):
            for i, w in enumerate(seg.split(" ")):
                words.append(((" " if i else "") + w, hi))
        for w, hi in words:
            ww = d.textlength(w, font=font)
            if width + ww > max_w and line:
                lines.append(line)
                w = w.lstrip()
                line, width = [], 0.0
                ww = d.textlength(w, font=font)
            while ww > max_w:  # 아주 긴 어절
                cut = len(w)
                while cut > 1 and d.textlength(w[:cut], font=font) > max_w:
                    cut -= 1
                lines.append([(w[:cut], hi)])
                w = w[cut:]
                ww = d.textlength(w, font=font)
            line.append((w, hi))
            width += ww
        lines.append(line)
    return lines


def _draw_lines(d, lines, font, x, y, color=INK, gap=1.28, mark=MARK, center=False) -> int:
    lh = int(font.size * gap)
    for line in lines:
        total = sum(d.textlength(t, font=font) for t, _ in line)
        cx = (W - total) / 2 if center else x
        for t, hi in line:
            tw = d.textlength(t, font=font)
            if hi and t.strip():
                lead = d.textlength(t[: len(t) - len(t.lstrip())], font=font)
                d.rectangle([cx + lead - 6, y + font.size * 0.52, cx + tw + 6, y + font.size * 1.08], fill=mark)
            d.text((cx, y), t, font=font, fill=color)
            cx += tw
        y += lh
    return y


def _text(d, text, font, x, y, max_w, **kw) -> int:
    return _draw_lines(d, _wrap(d, text, font, max_w), font, x, y, **kw)


def _fit(d, text, weight, start, min_size, max_w, max_lines):
    """최대 줄 수 안에 들어가는 가장 큰 글씨."""
    size = start
    while size > min_size:
        f = F(weight, size)
        if len(_wrap(d, text, f, max_w)) <= max_lines:
            return f
        size -= 4
    return F(weight, min_size)


# ---------------------------------------------------------------- 공통 틀
def _frame(i: int, total: int, brand: str, bg=PAPER, dark=False):
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    fg = (255, 255, 255) if dark else INK
    # 진행 표시 (몇 장 남았는지 보이면 끝까지 넘김)
    seg = (W - 2 * M - (total - 1) * 8) / total
    for k in range(total if _NAV[0] else 0):
        x0 = M + k * (seg + 8)
        on = k <= i
        off = (90, 100, 125) if dark else ((225, 190, 0) if bg == YELLOW else (225, 222, 212))
        d.rounded_rectangle([x0, 56, x0 + seg, 64], 4, fill=fg if on else off)
    f = F("bold", 30)
    d.text((M, H - 92), brand, font=f, fill=SUB if not dark else (200, 205, 220))
    return img, d, fg


def _swipe(d, color=INK):
    if not _NAV[0]:
        return
    f = F("bold", 32)
    t = "넘겨보기  →"
    d.text((W - M - d.textlength(t, font=f), H - 92), t, font=f, fill=color)


def _badge(d, text, x, y, bg=INK, fg=YELLOW, size=36) -> int:
    f = F("black", size)
    tw = d.textlength(text, font=f)
    d.rounded_rectangle([x, y, x + tw + 44, y + size + 30], 40, fill=bg)
    d.text((x + 22, y + 12), text, font=f, fill=fg)
    return y + size + 30


# ---------------------------------------------------------------- 슬라이드 종류
def _cover(s, i, n, brand):
    img, d, _ = _frame(i, n, brand, bg=YELLOW)
    y = 150
    if s.get("badge"):
        y = _badge(d, s["badge"], M, y) + 70
    ft = _fit(d, s.get("title", ""), "black", 132, 84, W - 2 * M, 4)
    y = _text(d, s.get("title", ""), ft, M, y, W - 2 * M, gap=1.16, mark=(255, 255, 255))
    if s.get("sub"):
        y += 34
        d.rectangle([M, y, M + 90, y + 10], fill=INK)
        _text(d, s["sub"], F("bold", 50), M, y + 44, W - 2 * M, color=INK, mark=(255, 255, 255))
    _swipe(d)
    return img


def _hook(s, i, n, brand):
    img, d, _ = _frame(i, n, brand)
    y = _text(d, s.get("title", ""), _fit(d, s.get("title", ""), "black", 92, 64, W - 2 * M, 3), M, 150, W - 2 * M, gap=1.2)
    y += 50
    for it in s.get("items", [])[:4]:
        fi = _fit(d, it, "bold", 48, 36, W - 2 * M - 170, 3)
        lines = _wrap(d, it, fi, W - 2 * M - 170)
        bh = max(132, int(len(lines) * fi.size * 1.3) + 64)
        d.rounded_rectangle([M, y, W - M, y + bh], 28, fill=(255, 255, 255), outline=(232, 228, 214), width=3)
        d.ellipse([M + 34, y + bh / 2 - 26, M + 86, y + bh / 2 + 26], fill=YELLOW)
        d.text((M + 46, y + bh / 2 - 26), "✓", font=F("black", 40), fill=INK)
        _draw_lines(d, lines, fi, M + 120, y + 32)
        y += bh + 26
    if s.get("body"):
        _text(d, s["body"], F("bold", 46), M, y + 20, W - 2 * M, color=INK)
    _swipe(d)
    return img


def _point(s, i, n, brand, idx):
    img, d, _ = _frame(i, n, brand)
    d.text((M, 140), f"{idx:02d}", font=F("black", 120), fill=YELLOW)
    y = _text(d, s.get("title", ""), _fit(d, s.get("title", ""), "black", 86, 60, W - 2 * M, 3), M, 300, W - 2 * M, gap=1.2)
    y += 36
    d.rectangle([M, y, M + 120, y + 10], fill=INK)
    y += 60
    body = s.get("body", "")
    _text(d, body, _fit(d, body, "medium", 56, 40, W - 2 * M, 8), M, y, W - 2 * M, gap=1.5, color=(40, 40, 40))
    _swipe(d)
    return img


def _number(s, i, n, brand):
    img, d, _ = _frame(i, n, brand, bg=NAVY, dark=True)
    y = 200
    if s.get("label"):
        y = _text(d, s["label"], F("bold", 54), M, y, W - 2 * M, color=(210, 216, 235), mark=(70, 84, 120)) + 30
    big = s.get("big", "")
    fb = _fit(d, big, "black", 190, 96, W - 2 * M, 1)
    d.text((M, y), big, font=fb, fill=YELLOW)
    y += int(fb.size * 1.3) + 20
    if s.get("body"):
        _text(d, s["body"], _fit(d, s["body"], "medium", 52, 38, W - 2 * M, 6), M, y, W - 2 * M,
              color=(255, 255, 255), gap=1.5, mark=(70, 84, 120))
    _swipe(d, color=(255, 255, 255))
    return img


def _table(s, i, n, brand):
    img, d, _ = _frame(i, n, brand)
    y = _text(d, s.get("title", ""), _fit(d, s.get("title", ""), "black", 84, 60, W - 2 * M, 2), M, 150, W - 2 * M, gap=1.2) + 40
    rows = s.get("rows", [])[:6]
    rh = 150 if len(rows) <= 4 else 120
    for k, (a, b) in enumerate(rows):
        bg = (255, 255, 255) if k % 2 == 0 else (250, 246, 232)
        d.rounded_rectangle([M, y, W - M, y + rh - 14], 24, fill=bg, outline=(232, 228, 214), width=2)
        fa, fbv = F("bold", 50), F("black", 64)
        d.text((M + 40, y + (rh - 14) / 2 - 30), str(a), font=fa, fill=SUB)
        tw = d.textlength(str(b), font=fbv)
        d.text((W - M - 40 - tw, y + (rh - 14) / 2 - 40), str(b), font=fbv, fill=INK)
        y += rh
    if s.get("note"):
        _text(d, s["note"], F("medium", 40), M, y + 20, W - 2 * M, color=SUB, gap=1.4)
    _swipe(d)
    return img


def _warning(s, i, n, brand):
    img, d, _ = _frame(i, n, brand)
    y = _badge(d, "⚠ 주의", M, 150, bg=RED, fg=(255, 255, 255), size=40) + 50
    y = _text(d, s.get("title", ""), _fit(d, s.get("title", ""), "black", 90, 60, W - 2 * M, 3), M, y, W - 2 * M, gap=1.2) + 50
    body = s.get("body", "")
    _text(d, body, _fit(d, body, "medium", 54, 40, W - 2 * M, 8), M, y, W - 2 * M, gap=1.5, color=(40, 40, 40))
    _swipe(d)
    return img


def _check(s, i, n, brand):
    img, d, _ = _frame(i, n, brand)
    y = _text(d, s.get("title", ""), _fit(d, s.get("title", ""), "black", 86, 60, W - 2 * M, 2), M, 150, W - 2 * M, gap=1.2) + 50
    for it in s.get("items", [])[:5]:
        d.rounded_rectangle([M, y + 6, M + 56, y + 62], 12, outline=INK, width=6)
        fl = _fit(d, it, "bold", 48, 36, W - 2 * M - 90, 2)
        y2 = _text(d, it, fl, M + 90, y, W - 2 * M - 90, gap=1.3)
        y = max(y2, y + 80) + 34
    _swipe(d)
    return img


def _cta(s, i, n, brand):
    img, d, _ = _frame(i, n, brand, bg=YELLOW)
    y = _text(d, s.get("title", "저장하고 부모님께 보내기"), _fit(d, s.get("title", ""), "black", 104, 70, W - 2 * M, 3),
              M, 200, W - 2 * M, gap=1.18, mark=(255, 255, 255)) + 50
    if s.get("body"):
        y = _text(d, s["body"], F("bold", 48), M, y, W - 2 * M, gap=1.45) + 60
    # 저장·공유 아이콘 (그림으로 그려서 어떤 폰트에서도 깨지지 않게)
    cx = M
    for label in ("저장", "공유"):
        d.rounded_rectangle([cx, y, cx + 400, y + 150], 30, fill=INK)
        if label == "저장":
            d.polygon([(cx + 50, y + 40), (cx + 100, y + 40), (cx + 100, y + 112), (cx + 75, y + 92), (cx + 50, y + 112)],
                      outline=YELLOW, width=7)
        else:
            d.polygon([(cx + 46, y + 74), (cx + 108, y + 42), (cx + 92, y + 112)], outline=YELLOW, width=7)
        d.text((cx + 140, y + 44), label + "하기", font=F("black", 56), fill=(255, 255, 255))
        cx += 430
    return img


def _center(img: Image.Image, cover: bool = False) -> Image.Image:
    """진행바(위)·브랜드(아래) 사이에서 내용 묶음을 세로 가운데로. 표지는 살짝 위쪽."""
    band = img.crop((0, 90, W, H - 120))
    bg = img.getpixel((W - 4, 100))
    diff = Image.new("RGB", band.size, bg)
    from PIL import ImageChops
    bbox = ImageChops.difference(band, diff).getbbox()
    if not bbox:
        return img
    top, bot = bbox[1], bbox[3]
    free = band.size[1] - (bot - top)
    target = int(free * (0.38 if cover else 0.46))
    dy = target - top
    if abs(dy) < 8:
        return img
    content = band.crop((0, top, W, bot))
    clean = Image.new("RGB", band.size, bg)
    clean.paste(content, (0, top + dy))
    img.paste(clean, (0, 90))
    return img


def render(slides: list[dict], brand: str, out_dir: Path, prefix: str, nav: bool = True) -> list[Path]:
    """nav=False 면 블로그 본문용(진행바·'넘겨보기' 표시 없음)."""
    _NAV[0] = nav
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(slides)
    paths, idx = [], 0
    for i, s in enumerate(slides):
        t = s.get("type") or ("cover" if i == 0 else "cta" if i == n - 1 else
                              "table" if s.get("rows") else "number" if s.get("big") else
                              "check" if s.get("items") else "point")
        if t == "cover":
            img = _cover(s, i, n, brand)
        elif t == "hook":
            img = _hook(s, i, n, brand)
        elif t == "number":
            img = _number(s, i, n, brand)
        elif t == "table":
            img = _table(s, i, n, brand)
        elif t == "warning":
            img = _warning(s, i, n, brand)
        elif t == "check":
            img = _check(s, i, n, brand)
        elif t == "cta":
            img = _cta(s, i, n, brand)
        else:
            idx += 1
            img = _point(s, i, n, brand, idx)
        img = _center(img, cover=(t == "cover"))
        p = out_dir / f"{prefix}_{i + 1:02d}.jpg"
        img.save(p, "JPEG", quality=92)  # 인스타 API는 JPEG
        paths.append(p)
    _NAV[0] = True
    return paths
