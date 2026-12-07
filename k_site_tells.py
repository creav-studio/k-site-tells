#!/usr/bin/env python3
"""k-site-tells: 한국어 웹페이지에서 'AI가 만든 티'를 찾아 줍니다.

쓰는 법
    python3 k_site_tells.py 페이지.html            # 같은 폴더의 CSS 도 함께 읽습니다
    python3 k_site_tells.py https://example.com    # 주소도 됩니다(첫 페이지 HTML·CSS 만)
    python3 k_site_tells.py 페이지.html --json

표준 라이브러리만 씁니다. 검사 결과는 바닥선입니다. 걸린 것이 없다고 좋은 디자인이라는 뜻은 아닙니다.
"""
from __future__ import annotations

import html as htmllib
import json
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, asdict
from pathlib import Path

UA = "k-site-tells/0.1"


# ---------------------------------------------------------------- 읽기
def fetch(src: str) -> tuple[str, str]:
    """HTML 과 거기서 연결한 CSS(로컬·같은 사이트)를 합쳐 돌려줍니다."""
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": UA})
        page = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
        css = []
        for href in re.findall(r'<link[^>]+rel=["\']?stylesheet["\']?[^>]*href=["\']([^"\']+)', page, re.I):
            url = urllib.parse.urljoin(src, href)
            if urllib.parse.urlparse(url).netloc != urllib.parse.urlparse(src).netloc:
                continue
            try:
                r = urllib.request.Request(url, headers={"User-Agent": UA})
                css.append(urllib.request.urlopen(r, timeout=20).read().decode("utf-8", "replace"))
            except Exception:
                pass
        return page, "\n".join(css)
    p = Path(src)
    page = p.read_text("utf-8", "replace")
    css = []
    for href in re.findall(r'<link[^>]+href=["\']([^"\']+\.css)["\']', page, re.I):
        if re.match(r"https?://|//", href):
            continue
        f = (p.parent / href.split("?")[0]).resolve()
        if f.exists():
            css.append(f.read_text("utf-8", "replace"))
    return page, "\n".join(css)


def split(page: str, linked_css: str) -> tuple[str, str, str]:
    styles = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", page, re.S | re.I))
    inline = "\n".join(re.findall(r'style="([^"]*)"', page))
    scripts = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", page, re.S | re.I))
    css = "\n".join([linked_css, styles, inline])
    body = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    return css, scripts, body


def visible_text(body: str) -> str:
    t = re.sub(r"<br\s*/?>", "\n", body, flags=re.I)
    t = re.sub(r"</(p|h[1-6]|li|div|section|a|span|td|th|figcaption|dt|dd|button)>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = htmllib.unescape(t)
    return "\n".join(re.sub(r"[ \t ]+", " ", l).strip() for l in t.splitlines() if l.strip())


def sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        out += [s.strip() for s in re.split(r"(?<=[.!?。])\s+", line) if s.strip()]
    return out


# ---------------------------------------------------------------- 색
def hex_rgb(h: str):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return None
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def is_beige(rgb) -> bool:
    r, g, b = rgb
    return r >= 236 and g >= 224 and 196 <= b <= 238 and 10 <= r - b <= 48 and r >= g >= b


def is_purple(rgb) -> bool:
    r, g, b = rgb
    return b > 150 and r > 90 and g < r - 20 and g < b - 50


# ---------------------------------------------------------------- 결과
@dataclass
class Hit:
    rule: str
    title: str
    weight: int
    evidence: list[str] = field(default_factory=list)
    fix: str = ""


def css_rules(css: str):
    """(선택자, 선언) 목록. @media 안쪽도 평평하게 꺼냅니다."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(sel.strip().split("}")[-1].strip(), decl) for sel, decl in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


PAGE_SEL = re.compile(r"(^|[\s,>])(html|body|main|:root)\b|\.(hero|wrap|wrapper|page|site|container|bg|section)\b|^section\b", re.I)
CODE_SEL = re.compile(r"\b(code|pre|kbd|samp|tt|var)\b|:root|^html|icon", re.I)
VENDOR = re.compile(r"--wp--preset|\.has-|\.alert|\.bg-warning|\.table|\.badge|\.btn|\.fc-|\.swal|\.slick", re.I)


SOFT = set("서온율담하윤결숨은채린아새별솔누리봄늘해도이가한칸빛나래여울슬란연소단로")
CLICHES = [
    "특별한 경험", "당신만을 위한", "여정", "진심을 담", "한 사람 한 사람", "최상의", "차원이 다른",
    "새로운 기준", "완벽한", "머무는 순간", "일상에 쉼표", "함께 만들어", "정성을 다해", "첫걸음",
    "그 이상의", "스며들", "오롯이", "온전히", "당신의 이야기", "가치를 더", "공간을 넘어", "그 자체",
    "감각적인", "숨 쉬는", "결을 따라", "본질에 집중", "고민에서 시작",
]
SERIF_KR = r"Noto Serif KR|Nanum ?Myeongjo|NanumMyeongjo|Gowun Batang|MaruBuri|Song Myung|Hahmlet|본명조|나눔명조|마루부리"
MONO = r"monospace|JetBrains|IBM Plex Mono|Space Mono|Roboto Mono|Fira Code|DM Mono|Geist Mono"


def check(page: str, linked_css: str) -> list[Hit]:
    css, js, body = split(page, linked_css)
    text = visible_text(body)
    sents = sentences(text)
    hits: list[Hit] = []

    # D1 베이지·크림 바탕
    # 페이지 바탕(html·body·main·:root 의 bg 변수·큰 구역)에 쓴 색만 봅니다. 알림 상자·프레임워크 색표는 뺍니다.
    beige = set()
    for sel, decl in css_rules(css):
        if VENDOR.search(sel) or not PAGE_SEL.search(sel):
            continue
        for d in re.findall(r"(?:background(?:-color)?|--[\w-]*(?:bg|paper|cream|base|canvas|surface|sand|ivory)[\w-]*)\s*:\s*([^;]+)", decl, re.I):
            beige |= {c for c in re.findall(r"#[0-9a-fA-F]{3,6}\b", d) if (rgb := hex_rgb(c)) and is_beige(rgb)}
    beige = sorted(beige)
    serif = bool(re.search(SERIF_KR, css + page, re.I))
    if beige:
        hits.append(Hit("D1", "베이지·크림 바탕", 3 if serif else 2, beige[:5] + (["+ 명조 제목 글꼴"] if serif else []),
                        "바탕색은 업체의 실물(벽·기구·간판·유니폼)에서 고르고, 근거를 한 문장으로 적을 수 없으면 흰색이나 무채색에서 시작합니다."))
    elif serif and re.search(r"h1[^{]*\{[^}]*(" + SERIF_KR + ")", css, re.I):
        hits.append(Hit("D2", "명조 제목 글꼴", 1, ["h1 에 명조 계열"], "명조는 업종 근거(한의원 간판, 출판사 등)가 있을 때만 씁니다."))

    # D3 구역 번호
    # 번호 바로 뒤(태그 0~4개 사이)에 제목이 오는 경우만 셉니다. 시계 눈금(00 06 12)·전화번호는 빼려는 것입니다.
    nums = re.findall(r">\s*(?:No\.?\s*)?(0[1-9])\s*[./]?\s*</[^>]+>\s*(?:<[^>]+>\s*){0,4}<(?:h[2-4]|dt|strong|b)\b(?![^>]*>\s*\d)", body)
    if len(nums) >= 2:
        hits.append(Hit("D3", "구역·항목 번호(01, 02 …)", 3, [f"{len(nums)}곳: " + ", ".join(nums[:6])],
                        "번호는 실제 순서가 있는 절차에만 씁니다. 구역 머리에 붙인 번호는 지웁니다."))

    # D4 고정폭 라벨
    mono = [f"{sel[:30]} {{ {m.strip()[:40]} }}" for sel, decl in css_rules(css) if not CODE_SEL.search(sel) and not VENDOR.search(sel)
            for m in re.findall(r"(?<![-\w])font-family\s*:\s*([^;]*(?:" + MONO + ")[^;]*)", decl, re.I)]
    if mono:
        hits.append(Hit("D4", "고정폭 글꼴 라벨", 2, mono[:3], "코드나 수치표가 아니면 고정폭 글꼴을 쓰지 않습니다."))

    # D5 테두리 글자
    if re.search(r"-webkit-text-stroke\s*:", css, re.I):
        hits.append(Hit("D5", "테두리만 있는 글자", 2, ["-webkit-text-stroke"], "속이 빈 큰 글자 장식을 빼고 글자 크기·굵기로 위계를 만듭니다."))

    # D6 흐르는 띠
    if re.search(r"<marquee|class=[\"'][^\"']*(marquee|ticker|ribbon-scroll)", page, re.I) or \
       re.search(r"@keyframes[^{]*\{[^@]*translateX\(\s*-?(50|100)%", css, re.I | re.S):
        hits.append(Hit("D6", "옆으로 흘러가는 글자 띠", 1, ["marquee/ticker 또는 translateX(-50%) 무한 반복"],
                        "띠에 손님이 쓸 사실(24시간 진료, 오늘 운영 시간)이 없으면 뺍니다. 구호만 흐르는 띠는 AI 작업물로 읽힙니다."))

    # D7 따라오는 커서
    if re.search(r"mousemove", js) and re.search(r"cursor", js + css, re.I) and re.search(r"position\s*:\s*fixed", css):
        hits.append(Hit("D7", "마우스를 따라오는 원", 1, ["mousemove + fixed cursor"], "업체 홈페이지에는 필요 없는 장식입니다."))

    # D8 영어 눈썹 라벨
    eyebrows = re.findall(r">\s*([A-Z][A-Za-z&·.'’ ]{2,28})\s*</[^>]+>\s*(?:<[^h>][^>]*>\s*)*<h[1-3]", body)
    eyebrows = [e.strip() for e in eyebrows if not re.search(r"[가-힣]", e) and len(e.split()) <= 4]
    if len(eyebrows) >= 2:
        hits.append(Hit("D8", "제목 위 작은 영어 머리말", 1, eyebrows[:6],
                        "디자인이 좋은 실제 병원 사이트도 자주 씁니다. 다른 항목과 함께 걸릴 때만 의심합니다. 쓸 거면 내용이 있는 말(진료 이름)로 씁니다."))

    # D9 보라 그라디언트·그라디언트 글자
    grads = [g for sel, decl in css_rules(css) if not VENDOR.search(sel) and not VENDOR.search(decl) for g in re.findall(r"linear-gradient\(([^;]+)\)", decl)]
    grads = [g for g in grads if not re.search(r"(\d+%)\s*,\s*#[0-9a-fA-F]{3,6}\s+\1", g)]  # 두 색을 딱 자른 면은 그라디언트가 아닙니다
    purple = [g[:70] for g in grads if any((rgb := hex_rgb(c)) and is_purple(rgb) for c in re.findall(r"#[0-9a-fA-F]{3,6}\b", g))]
    if purple or re.search(r"background-clip\s*:\s*text", css, re.I):
        hits.append(Hit("D9", "보라 그라디언트·그라디언트 글자", 2, purple[:2] or ["background-clip: text"], "색은 업체 사실에서 하나만 고르고 면은 단색으로 씁니다."))

    # D10 숫자 요약 줄
    stats = re.findall(r">\s*[\d,.]+\s*(?:\+|%|년|명|건|곳|만)\s*<", body)
    if len(stats) >= 3:
        hits.append(Hit("D10", "숫자 요약 줄", 1, [f"{len(stats)}개"], "근거 없는 숫자 띠는 빼고, 확인된 숫자만 문장 안에 씁니다."))

    # D11 제목 이모지
    emo = re.findall(r"<h[1-4][^>]*>[^<]*[\U0001F300-\U0001FAFF✨⭐]", body)
    if emo:
        hits.append(Hit("D11", "제목 이모지", 1, [f"{len(emo)}곳"], "업체 홈페이지 제목에는 이모지를 넣지 않습니다."))

    # C1 다짐형 과정 문장
    c1 = [s for s in sents if re.search(r"(기|하기) 전에.{0,25}먼저", s)]
    if c1:
        hits.append(Hit("C1", "'~하기 전에 ~먼저 ~합니다' 다짐형", 3, c1[:3],
                        "과정을 설명하지 말고 사실을 적습니다. 예) '치과보존과 전문의가 진료하는 신경치료 치과'"))

    # C2 대구
    c2 = [s for s in sents if re.search(r"(이|가) 아니라|이 아닌 [가-힣]+(입니다|을|를)|만이 아닌", s)]
    if c2:
        hits.append(Hit("C2", "'A가 아니라 B' 대구", 1, c2[:3], "부정하는 앞부분을 지우고 B만 사실로 씁니다."))

    # C3 해요체
    yo = [s for s in sents if re.search(r"[가-힣](어요|아요|해요|에요|예요|죠|드려요|돼요)[.!?]?$", s) and not re.search(r"[!~]{1}|ㅎㅎ|ㅋ", s) and len(s) < 80]
    hamnida = [s for s in sents if re.search(r"(니다|니까)[.!?]?$", s)]
    if len(yo) >= 3 and len(yo) >= len(hamnida) * 0.5:
        hits.append(Hit("C3", "업체 소개에 해요체", 2, yo[:3], "실제 업체 사이트의 본문은 대부분 합니다체입니다."))

    # C4 상투어
    found = [w for w in CLICHES if w in text]
    if found:
        hits.append(Hit("C4", "광고 상투어", min(3, len(found)), found[:8], "그 업체만의 사실(연도·위치·장비·시간·인원)로 바꿉니다."))

    # C5 페이지가 자기를 안내하는 문장
    c5 = [s for s in sents if re.search(r"(에|에서) (적었|정리했|모았|담았)습니다|아래에서 (확인|보실)", s)]
    if c5:
        hits.append(Hit("C5", "페이지가 자기를 안내하는 문장", 1, c5[:3], "손님이 새로 알게 되는 사실이 없는 문장은 지웁니다."))

    # C6 대상 없는 추상 동작
    c6 = [s for s in sents if re.search(r"(순서|방향|기준|답|균형)(부터|을|를)? ?(먼저 )?(정합|잡습|세웁|찾습|맞춥)니다", s)]
    if c6:
        hits.append(Hit("C6", "대상 없는 추상 동작", 2, c6[:3], "무엇의 순서·기준인지 문장 안에 넣거나, 사실 문장으로 바꿉니다."))

    # C7 지어낸 두 글자 이름
    title = re.search(r"<title>([^<|·\-–—]+)", page, re.I)
    if title:
        name = re.match(r"\s*([가-힣]{2})(?:\s|$|[가-힣]*(?:필라테스|피부과|치과|한의원|동물병원|의원|스튜디오|인테리어|세무|펜션|카페))", title.group(1))
        if name and all(ch in SOFT for ch in name.group(1)):
            hits.append(Hit("C7", "지어낸 두 글자 순우리말풍 이름", 2, [name.group(1)],
                            "그 업종 실제 이름 유형(원장 이름·지역·외래어·한자어)에서 고릅니다."))

    # C8 줄표
    dash = len(re.findall(r"[가-힣]\s?[—–]\s?[가-힣]", text))
    if dash >= 2:
        hits.append(Hit("C8", "문장 안 줄표(—)", 1, [f"{dash}곳"], "줄표 대신 문장을 나누거나 쉼표를 씁니다."))

    return hits


def report(src: str, hits: list[Hit]) -> str:
    score = sum(h.weight for h in hits)
    grade = "낮음" if score <= 2 else "보통" if score <= 6 else "높음"
    lines = [f"k-site-tells  {src}", f"AI 티 점수 {score} ({grade})  걸린 항목 {len(hits)}개", ""]
    for h in sorted(hits, key=lambda h: -h.weight):
        lines.append(f"[{h.rule}] {h.title}  +{h.weight}")
        for e in h.evidence:
            lines.append(f"    · {e[:90]}")
        lines.append(f"    → {h.fix}")
    if not hits:
        lines.append("걸린 항목이 없습니다. 이 검사는 바닥선이라 디자인 품질까지 보증하지는 않습니다.")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    rc = 0
    for src in args:
        page, css = fetch(src)
        hits = check(page, css)
        if "--json" in argv:
            print(json.dumps({"source": src, "score": sum(h.weight for h in hits), "hits": [asdict(h) for h in hits]}, ensure_ascii=False, indent=2))
        else:
            print(report(src, hits) + "\n")
        rc = max(rc, 1 if sum(h.weight for h in hits) > 6 else 0)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
