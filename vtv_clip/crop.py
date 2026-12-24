"""グレー余白判定とカメラ画像の切り抜き（プラットフォーム非依存）。"""

from __future__ import annotations

from collections import Counter

from PIL import Image, ImageChops

# 平坦なグレーとみなす許容差。生の画面はほぼ一致する。
# 広げすぎると、画像の中の灰色まで枠と誤認する。
CANVAS_TOLERANCE = 4
MIN_MARGIN = 16
MIN_CONTENT_WIDTH = 80
# 細長い画像でも、この行数あれば横のグレー帯とみなす。
MIN_BAND_ROWS = 8
# グレー帯を横切る検査線。これより太い色の塊は画像の一部とみなす。
OVERLAY_SPAN = 12
# 代表色の検出は縮小画像で行う。切り抜き位置は元の解像度で決める。
_DETECT_SCALE = 4


def _luminance(rgb: tuple[int, int, int]) -> float:
    return (rgb[0] + rgb[1] + rgb[2]) / 3.0


def _chroma(rgb: tuple[int, int, int]) -> int:
    return max(rgb) - min(rgb)


def _detect_canvas_color_full(rgb: Image.Image) -> tuple[int, int, int]:
    """左寄りの、長く続く平坦なグレーの代表色を返す。"""
    width, height = rgb.size
    pixels = rgb.load()
    buckets: Counter[tuple[int, int, int]] = Counter()

    for y in range(0, height, 2):
        x = 0
        while x < width:
            color = pixels[x, y]
            if _chroma(color) > 8 or not (60 <= _luminance(color) <= 190):
                x += 1
                continue
            start = x
            base = color
            x += 1
            while x < width:
                sample = pixels[x, y]
                if _chroma(sample) > 8:
                    break
                if any(abs(sample[i] - base[i]) > 6 for i in range(3)):
                    break
                x += 1
            length = x - start
            if length >= 24 and start < width * 0.85:
                key = tuple((channel // 4) * 4 for channel in base)
                buckets[key] += length

    if not buckets:
        raise LookupError("グレーの表示領域が見つかりません。")
    color, _ = buckets.most_common(1)[0]
    return color


def _detect_canvas_color_scaled(rgb: Image.Image, scale: int) -> tuple[int, int, int]:
    """縮小画像で代表色を拾う。判定条件は元画像の検出と同じ比率にそろえる。"""
    width, height = rgb.size
    small_w = max(1, width // scale)
    small_h = max(1, height // scale)
    small = rgb.resize((small_w, small_h), Image.Resampling.NEAREST)
    data = small.tobytes()
    buckets: Counter[tuple[int, int, int]] = Counter()
    min_len = max(3, 24 // scale)

    for y in range(0, small_h, 2):
        row = y * small_w * 3
        x = 0
        while x < small_w:
            i = row + x * 3
            red, green, blue = data[i], data[i + 1], data[i + 2]
            high = red if red >= green else green
            if blue > high:
                high = blue
            low = red if red <= green else green
            if blue < low:
                low = blue
            lum = (red + green + blue) / 3.0
            if high - low > 8 or not (60 <= lum <= 190):
                x += 1
                continue
            start = x
            base_r, base_g, base_b = red, green, blue
            x += 1
            while x < small_w:
                i = row + x * 3
                sr, sg, sb = data[i], data[i + 1], data[i + 2]
                high = sr if sr >= sg else sg
                if sb > high:
                    high = sb
                low = sr if sr <= sg else sg
                if sb < low:
                    low = sb
                if high - low > 8:
                    break
                if abs(sr - base_r) > 6 or abs(sg - base_g) > 6 or abs(sb - base_b) > 6:
                    break
                x += 1
            length = x - start
            if length >= min_len and start < small_w * 0.85:
                key = ((base_r // 4) * 4, (base_g // 4) * 4, (base_b // 4) * 4)
                buckets[key] += length

    if not buckets:
        raise LookupError("グレーの表示領域が見つかりません。")
    color, _ = buckets.most_common(1)[0]
    return color


def detect_canvas_color(image: Image.Image) -> tuple[int, int, int]:
    """左寄りの、長く続く平坦なグレーの代表色を返す。"""
    rgb = image.convert("RGB")
    if min(rgb.size) >= 80:
        try:
            return _detect_canvas_color_scaled(rgb, _DETECT_SCALE)
        except LookupError:
            pass
    return _detect_canvas_color_full(rgb)


def _is_canvas(
    color: tuple[int, int, int],
    canvas: tuple[int, int, int],
    tolerance: int,
) -> bool:
    return _chroma(color) <= 10 and all(
        abs(color[i] - canvas[i]) <= tolerance for i in range(3)
    )


class _Scan:
    """元画像の画素と、グレー余白マスクをまとめて参照する。"""

    def __init__(self, rgb: Image.Image, canvas: tuple[int, int, int], tolerance: int) -> None:
        self.width, self.height = rgb.size
        self.data = rgb.tobytes()
        red, green, blue = rgb.split()
        brightest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
        chroma_ok = ImageChops.subtract(brightest, darkest).point(
            lambda value: 255 if value <= 10 else 0
        )
        diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, canvas))
        diff_r, diff_g, diff_b = diff.split()
        near = diff_r.point(lambda value, limit=tolerance: 255 if value <= limit else 0)
        near = ImageChops.multiply(
            near, diff_g.point(lambda value, limit=tolerance: 255 if value <= limit else 0)
        )
        near = ImageChops.multiply(
            near, diff_b.point(lambda value, limit=tolerance: 255 if value <= limit else 0)
        )
        self.mask = ImageChops.multiply(near, chroma_ok).tobytes()

    def rgb_at(self, x: int, y: int) -> tuple[int, int, int]:
        index = (y * self.width + x) * 3
        data = self.data
        return data[index], data[index + 1], data[index + 2]

    def is_canvas(self, x: int, y: int) -> bool:
        return self.mask[y * self.width + x] != 0


def _bridge_span(scan: _Scan, x: int, y: int, width: int) -> int:
    """グレーを横切る細い色線の幅。線でなければ 0。

    線のあとでグレーが続かない（カメラ画像そのもの）場合は橋を架けない。
    """
    if x >= width or scan.is_canvas(x, y):
        return 0
    end = x
    limit = min(width, x + OVERLAY_SPAN + 1)
    colorful = False
    while end < limit:
        if scan.is_canvas(end, y):
            break
        if _chroma(scan.rgb_at(end, y)) >= 16:
            colorful = True
        end += 1
    span = end - x
    if span == 0 or span > OVERLAY_SPAN or not colorful:
        return 0
    if end >= width or not scan.is_canvas(end, y):
        return 0
    return span


def _near_canvas_span(
    scan: _Scan,
    x: int,
    y: int,
    width: int,
    canvas: tuple[int, int, int],
) -> int:
    """許容差からわずかに外れた、ごく短いグレーの切れ目。"""
    if x >= width or scan.is_canvas(x, y):
        return 0
    canvas_luminance = _luminance(canvas)
    end = x
    limit = min(width, x + 4)
    while end < limit:
        if scan.is_canvas(end, y):
            break
        sample = scan.rgb_at(end, y)
        if _chroma(sample) >= 16:
            return 0
        if abs(_luminance(sample) - canvas_luminance) > 24:
            return 0
        end += 1
    span = end - x
    if span == 0 or span > 3:
        return 0
    if end >= width or not scan.is_canvas(end, y):
        return 0
    return span


def _consume_canvas(scan: _Scan, x: int, y: int, width: int, canvas: tuple[int, int, int]) -> int:
    """x からグレーが続く位置まで進む。細い色線はグレーの一部として飛ばす。"""
    mask = scan.mask
    row = y * scan.width
    while x < width:
        if mask[row + x]:
            gap = mask.find(b"\x00", row + x, row + width)
            x = width if gap < 0 else gap - row
            continue
        span = _bridge_span(scan, x, y, width)
        if not span:
            span = _near_canvas_span(scan, x, y, width, canvas)
        if span:
            x += span
            continue
        break
    return x


def _left_canvas_run(scan: _Scan, y: int, width: int, canvas: tuple[int, int, int]):
    """左端付近から続くグレー帯。(開始, 終了の次) を返す。"""
    row = y * scan.width
    start = scan.mask.find(b"\xff", row, row + min(80, width))
    if start < 0:
        return None
    start -= row
    x = start
    x = _consume_canvas(scan, x, y, width, canvas)
    if x - start < MIN_MARGIN:
        return None
    return start, x


def _right_content_edge(
    scan: _Scan,
    y: int,
    width: int,
    content_left: int,
    canvas: tuple[int, int, int],
):
    """画像の右にあるグレー帯の手前。帯が無ければ None。"""
    x = content_left
    while x < width:
        if scan.mask[y * scan.width + x]:
            start = x
            x = _consume_canvas(scan, x, y, width, canvas)
            if x - start >= MIN_MARGIN and start - content_left >= MIN_CONTENT_WIDTH:
                return start - 1
            continue
        x += 1
    return None


def _canvas_ratio(scan: _Scan, xs, ys) -> float:
    """指定した画素のうち、グレー余白である割合。"""
    total = 0
    canvas_count = 0
    for y in ys:
        for x in xs:
            total += 1
            if scan.is_canvas(x, y):
                canvas_count += 1
    if total == 0:
        return 1.0
    return canvas_count / total


def _dominant_value(values: list[int], tolerance: int = 8) -> int:
    rounded = [(value // 4) * 4 for value in values]
    mode, _ = Counter(rounded).most_common(1)[0]
    cluster = [value for value in values if abs(value - mode) <= tolerance]
    cluster.sort()
    return cluster[len(cluster) // 2]


def _take_length_cluster(rows: list[tuple]) -> tuple[list[tuple], list[tuple]]:
    """いちばん多い長さの行を取り出す。残りも返す。"""
    mode = _dominant_value([row[3] for row in rows], tolerance=16)
    tolerance = max(16, int(mode * 0.12))
    group = [row for row in rows if abs(row[3] - mode) <= tolerance]
    rest = [row for row in rows if abs(row[3] - mode) > tolerance]
    return group, rest


def _side_margin_rows(framed: list[tuple]) -> tuple[list[tuple], list[tuple]]:
    """画像の横にある短いグレー帯と、上下に広がる長い帯を分ける。

    画像が縦に長いときは短い帯の行数が多い。細長い画像では、上下の長い帯の方が多い。
    """
    clusters = []
    rest = framed
    while rest and len(clusters) < 4:
        group, rest = _take_length_cluster(rest)
        if len(group) < MIN_BAND_ROWS:
            break
        clusters.append(group)
    if not clusters:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    def length_of(group: list[tuple]) -> int:
        return _dominant_value([row[3] for row in group])

    longest = max(clusters, key=length_of)
    shorter = [group for group in clusters if group is not longest]
    side_rows = max(shorter, key=len) if shorter else longest
    bar_rows = longest if side_rows is not longest else []
    return side_rows, bar_rows


def _box_between_bars(scan: _Scan, width: int, canvas: tuple[int, int, int], framed: list[tuple]):
    """左にグレーが無い画像を、上下の長いグレー帯のあいだから決める。

    見つからなければ None。戻り値は (left, top, right, bottom)。
    """
    long_rows = [row for row in framed if row[3] >= MIN_CONTENT_WIDTH]
    if len(long_rows) < MIN_BAND_ROWS:
        return None
    far = _dominant_value([row[2] for row in long_rows])
    bars = [row for row in long_rows if abs(row[2] - far) <= 12 and row[3] >= width * 0.45]
    if len(bars) < MIN_BAND_ROWS:
        return None
    bars.sort(key=lambda row: row[0])
    spans = []
    start = prev = bars[0][0]
    for row in bars[1:]:
        if row[0] - prev > 3:
            spans.append((start, prev))
            start = row[0]
        prev = row[0]
    spans.append((start, prev))
    spans = [span for span in spans if span[1] - span[0] + 1 >= MIN_BAND_ROWS]
    if len(spans) < 2:
        return None

    gray_left = _dominant_value([row[1] for row in bars])
    gray_right = far - 1
    if gray_right - gray_left < MIN_CONTENT_WIDTH:
        return None

    best = None
    for upper, lower in zip(spans, spans[1:]):
        top = upper[1] + 1
        bottom = lower[0] - 1
        if bottom - top + 1 < MIN_BAND_ROWS:
            continue
        photo_rows = 0
        checked = 0
        for y in range(top, bottom + 1, 2):
            checked += 1
            ratio = _canvas_ratio(scan, range(gray_left, gray_right + 1, 4), (y,))
            if ratio < 0.65:
                photo_rows += 1
        if checked == 0 or photo_rows / checked < 0.45:
            continue
        if best is None or photo_rows > best[0]:
            best = (photo_rows, gray_left, top, gray_right, bottom)
    if best is None:
        return None

    _, left, top, right, bottom = best

    def column_luminance(x: int) -> float:
        total = 0.0
        count = 0
        for y in range(top, bottom + 1, 2):
            color = scan.rgb_at(x, y)
            total += (color[0] + color[1] + color[2]) / 3.0
            count += 1
        return total / count if count else 0.0

    image_luminance = column_luminance(left)
    while left > 0 and gray_left - left < 24:
        ratio = _canvas_ratio(scan, (left - 1,), range(top, bottom + 1, 2))
        if ratio >= 0.5 or abs(column_luminance(left - 1) - image_luminance) > 40:
            break
        left -= 1

    edges = []
    for y in range(top, bottom + 1, 2):
        edge = _right_content_edge(scan, y, min(width, right + 2), left, canvas)
        if edge is not None and edge < right - 2:
            edges.append(edge)
    if len(edges) >= max(MIN_BAND_ROWS, (bottom - top) // 4):
        right = _dominant_value(edges)
    return left, top, right, bottom


def find_camera_box(image: Image.Image) -> tuple[int, int, int, int]:
    """カメラ画像の (left, top, right, bottom)。right/bottom は含む。"""
    rgb = image.convert("RGB")
    width, height = rgb.size
    canvas = detect_canvas_color(rgb)
    scan = _Scan(rgb, canvas, CANVAS_TOLERANCE)

    framed = []
    for y in range(height):
        run = _left_canvas_run(scan, y, width, canvas)
        if run:
            framed.append((y, run[0], run[1], run[1] - run[0]))
    if len(framed) < MIN_BAND_ROWS:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    side_rows, bar_rows = _side_margin_rows(framed)
    if len(side_rows) < MIN_BAND_ROWS:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    content_left = _dominant_value([end for _, _, end, _ in side_rows])
    aligned = [row for row in side_rows if abs(row[2] - content_left) <= 10]
    if len(aligned) < MIN_BAND_ROWS:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    rights = []
    for y, _, _, _ in aligned:
        edge = _right_content_edge(scan, y, width, content_left, canvas)
        if edge is not None:
            rights.append(edge)
    from_band = False
    if len(rights) >= len(aligned) * 0.5:
        content_right = _dominant_value(rights)
    elif bar_rows:
        content_right = _dominant_value([end for _, _, end, _ in bar_rows]) - 1
    else:
        band = _box_between_bars(scan, width, canvas, framed)
        if band is None:
            raise LookupError("画像の右端を決められません。")
        content_left, top, content_right, bottom = band
        from_band = True

    if not from_band:
        top = min(y for y, _, _, _ in aligned)
        bottom = max(y for y, _, _, _ in aligned)

    def margin_row(y: int) -> bool:
        return _canvas_ratio(scan, range(content_left, content_right + 1), (y,)) > 0.8

    def margin_column(x: int) -> bool:
        return _canvas_ratio(scan, (x,), range(top, bottom + 1)) > 0.8

    while top < bottom and margin_row(top):
        top += 1
    while bottom > top and margin_row(bottom):
        bottom -= 1
    while content_left < content_right and margin_column(content_left):
        content_left += 1
    while content_right > content_left and margin_column(content_right):
        content_right -= 1

    if bottom - top < MIN_BAND_ROWS or content_right - content_left < MIN_CONTENT_WIDTH:
        raise LookupError("切り抜ける画像が小さすぎます。")
    return content_left, top, content_right, bottom


def crop_camera_image(image: Image.Image) -> Image.Image:
    left, top, right, bottom = find_camera_box(image)
    return image.crop((left, top, right + 1, bottom + 1))
