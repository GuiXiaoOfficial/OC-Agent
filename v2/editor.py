"""Pure WF04/WF05 transforms. Persistence and asset lineage belong to library.

Port of workflow/v1.1/production_pilot/{model,book,engine}.py. The originals
change the working directory at import and are bound to a frozen case catalog.
"""
import io
import re

import cv2
import numpy as np
from PIL import Image, ImageFilter, ImageOps

import core as c


def _open(key):
    import workflow as wf
    path = wf.source(key)
    wf.allow_source(key)
    raw = path.read_bytes()
    c.check(c.digest(raw) == key, '输入图片摘要不匹配')
    size = wf.png(raw)
    with Image.open(io.BytesIO(raw)) as im:
        result = ImageOps.exif_transpose(im)
    c.check(result.size == size, '原图方向与申报尺寸不符')
    return result


def _int(n, low, high, label):
    c.check(type(n) is int and low <= n <= high, f'{label}须为 {low}–{high} 的整数')
    return n


def _distance(m):
    return cv2.distanceTransform(m, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)


def mask(q):
    """Validate the submitted, opaque binary selection. Rebuild both channels."""
    return _mask(q['edit'], _open(q['source']).size)


def _mask(e, size):
    c.check(type(e) is dict and set(e) == {'mask', 'feather', 'grow'}, '选区参数不完整')
    n = e['feather']
    c.check(type(n) in (int, float) and 0 <= n <= 64, '内羽化须在 0–64 px 之间')
    grow = _int(e['grow'], 0, 128, '加噪扩张')
    im = _open(e['mask'])
    c.check(im.size == size, '原图与选区尺寸不一致')
    rgba = np.asarray(im.convert('RGBA'))
    m = np.ascontiguousarray(rgba[:, :, 0])
    c.check((rgba[:, :, 3] == 255).all() and (rgba[:, :, 1] == m).all()
            and (rgba[:, :, 2] == m).all() and ((m == 0) | (m == 255)).all(),
            '仅接受不透明的纯黑白选区，请用编辑器导入并核对')
    count = int(np.count_nonzero(m))
    c.check(10 < count < m.size, '局部编辑至少选择 11 个像素，且须保留未选区域')
    alpha = noise = m
    if n:
        # Smoothstep inside the boundary only. A minimum of 1 preserves the
        # exact support even for thin strokes with a wide feather.
        x = np.clip((_distance(m) - .5) / max(1, n), 0, 1)
        alpha = np.uint8(np.rint(x * x * (3 - 2 * x) * 255))
        alpha[(m > 0) & (alpha == 0)] = 1
    if grow:
        noise = np.uint8(_distance(255 - m) <= grow) * 255
    stats = dict(size=list(size), allowed=count, noise_pixels=int(np.count_nonzero(noise)),
                 bbox=list(Image.fromarray(m).getbbox()), mask_sha256=e['mask'],
                 alpha_l8_sha256=c.digest(alpha.tobytes()), noise_l8_sha256=c.digest(noise.tobytes()),
                 feather=n, grow=grow)
    return Image.fromarray(alpha), Image.fromarray(noise), stats


def audit(src, result, alpha):
    c.check(src.size == result.size == alpha.size and alpha.mode == 'L', '局部编辑尺寸或蒙版格式不匹配')
    a, b = np.asarray(src.convert('RGB')), np.asarray(result.convert('RGB'))
    delta = np.any(a != b, axis=2)
    m = np.asarray(alpha)
    outside = int(np.count_nonzero(delta[m == 0]))
    c.check(not outside, f'选区外有 {outside} 个 RGB 像素变化')
    c.check(delta.any(), '没有像素改变，请调整选区或强度')
    return dict(changed=int(delta.sum()), allowed=int(np.count_nonzero(m)),
                outside_changed=outside, roi=list(Image.fromarray(delta).getbbox()))


def _tint(src, alpha, e):
    def color(h):
        c.check(type(h) is str and re.fullmatch('#[0-9a-fA-F]{6}', h), '颜色格式错误')
        return np.array(list(bytes.fromhex(h[1:])), np.float32)

    top, low = color(e['top']), color(e['low'])
    gradient = _int(e['gradient'], 0, 100, '渐变') / 100
    strength = _int(e['strength'], 1, 100, '换色强度') / 100
    # Retain V1.1 luminance detail and its 57% base-lightness adjustment.
    # Tile the blend along y to bound peak memory for a 4096-pixel original.
    box = alpha.getbbox()
    x = np.asarray(src.crop(box).convert('RGB'))
    m = np.asarray(alpha.crop(box))
    weight = np.array([.2126, .7152, .0722], np.float32)
    lum = x @ weight
    base = float(lum[m > 0].mean())
    out = src.copy()
    for y in range(0, len(m), 128):
        end = min(y + 128, len(m))
        f = np.arange(y, end, dtype=np.float32)[:, None, None] / max(1, len(m) - 1) * gradient
        tone = top * (1 - f) + low * f
        light = (tone @ weight)[:, :, None]
        target = lum[y:end, :, None] + tone - light + .57 * (light - base)
        w = m[y:end, :, None].astype(np.float32) * (strength / 255)
        block = np.uint8(np.clip(np.rint(x[y:end] * (1 - w) + target * w), 0, 255))
        out.paste(Image.fromarray(block), (box[0], box[1] + y))
    if src.mode == 'RGBA':
        out.putalpha(src.getchannel('A'))
    return out


def process(q):
    c.check(type(q) is dict and set(q) == {'source', 'parent', 'edit'}
            and type(q['edit']) is dict and type(q['parent']) is str, '编辑参数不完整')
    e = q['edit']
    image = _open(q['source'])
    src = image.convert('RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB')
    metadata = dict(q, input_size=list(src.size), engine='studio-cpu-v2')
    if e.get('op') == 'tint':
        c.check(set(e) == {'op', 'top', 'low', 'strength', 'gradient', 'mask', 'feather', 'grow'}
                and e['grow'] == 0, '换色参数错误，CPU 不使用加噪扩张')
        alpha, _, stats = _mask({k: e[k] for k in ('mask', 'feather', 'grow')}, src.size)
        out = _tint(src, alpha, e)
        metadata.update(selection=stats, audit=audit(src, out, alpha))
    elif e.get('op') == 'enhance':
        c.check(set(e) == {'op', 'scale', 'amount'}, '画质参数错误')
        scale = e['scale']
        amount = _int(e['amount'], 0, 250, '锐化')
        c.check(type(scale) in (int, float) and scale in (1, 1.5, 2, 3, 4)
                and (scale > 1 or amount > 0), '请选择放大倍率或设置锐化强度')
        size = tuple(int(v * scale + .5) for v in src.size)
        c.check(max(size) <= 4096, '放大后单边不得超过 4096 px，请降低倍率')
        out = src.resize(size, Image.Resampling.LANCZOS) if scale > 1 else src
        if amount:
            opacity = out.getchannel('A') if out.mode == 'RGBA' else None
            out = out.filter(ImageFilter.UnsharpMask(radius=1.2, percent=amount, threshold=3))
            if opacity is not None:
                out.putalpha(opacity)
        metadata.update(interpolation='Lanczos' if scale > 1 else None, radius=1.2, threshold=3)
    else:
        raise ValueError('未知 CPU 处理类型')
    buf = io.BytesIO()
    out.info.clear()
    out.save(buf, 'PNG')
    raw = buf.getvalue()
    c.check(len(raw) <= 24 * 1024**2, '成图超过 24 MiB，请降低倍率')
    metadata.update(output_size=list(out.size), output_sha256=c.digest(raw))
    return raw, metadata
