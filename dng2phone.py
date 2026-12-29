"""
dng2phone.py - 从华为(及一般) DNG 中无损取出手机已渲染的内嵌 JPG 预览，
并生成保留手机观感的 P3 版 + 兼容 sRGB 版。
用法:
    python dng2phone.py "照片.dng"
    python dng2phone.py "文件夹"            # 批量处理文件夹里的 *.dng
    python dng2phone.py "a.dng" -o "输出目录"
本地运行，不需联网；依赖 Pillow (PIL)。
"""
import io, os, struct, sys, argparse
from PIL import Image, ImageCms

TAG = {
    254:'NewSubfileType',255:'SubfileType',256:'ImageWidth',257:'ImageLength',258:'BitsPerSample',
    259:'Compression',262:'PhotometricInterpretation',273:'StripOffsets',278:'RowsPerStrip',
    279:'StripByteCounts',277:'SamplesPerPixel',284:'PlanarConfiguration',322:'TileWidth',
    323:'TileLength',324:'TileOffsets',325:'TileByteCounts',330:'SubIFDs',34665:'ExifIFD',
    34675:'ICCProfile',50706:'DNGVersion',50740:'DNGPrivateData',50827:'OriginalRawFileName',
    50833:'CurrentICCProfile',50931:'CameraCalibrationSignature',50942:'ProfileCopyright',
    50943:'ForwardMatrix1',50944:'ForwardMatrix2',50945:'PreviewApplicationName',
    50946:'PreviewApplicationVersion',50949:'PreviewColorSpace'
}
TYPE_SIZE = {1:1,2:1,3:2,4:4,5:8,6:1,7:1,8:2,9:4,10:8,11:4,12:8,13:4}

def read_ifds(data):
    """返回所有 IFD 的 (offset, {tag: (type, count, raw_bytes, value_offset)})"""
    endian = '<' if data[:2] == b'II' else '>'
    out = []
    seen = set()
    def walk(off, label):
        chain = 0
        while off and off not in seen and chain < 64:
            seen.add(off); chain += 1
            if off + 2 > len(data): break
            n = struct.unpack(endian + 'H', data[off:off+2])[0]
            if off + 2 + n*12 + 4 > len(data): break
            entries = {}
            subs = []
            for i in range(n):
                e = data[off+2+i*12: off+14+i*12]
                t, typ, cnt = struct.unpack(endian + 'HHI', e[:8])
                sz = TYPE_SIZE.get(typ, 1) * cnt
                if sz <= 4:
                    raw = e[8:8+sz]; voff = off+2+i*12+8
                else:
                    voff = struct.unpack(endian + 'I', e[8:12])[0]
                    raw = data[voff:voff+sz]
                entries[t] = (typ, cnt, raw, voff)
                if t == 330:  # SubIFDs
                    try:
                        for j in range(cnt):
                            subs.append(struct.unpack(endian + 'I', raw[j*4:j*4+4])[0])
                    except Exception: pass
                if t == 34665:  # ExifIFD
                    try: subs.append(struct.unpack(endian + 'I', raw[:4])[0])
                    except Exception: pass
            out.append((off, label, entries))
            for s in subs:
                walk(s, label + '/sub')
            off = struct.unpack(endian + 'I', data[off+2+n*12: off+6+n*12])[0]
    first = struct.unpack(endian + 'I', data[4:8])[0]
    walk(first, 'IFD0')
    return endian, out

def get_ints(entries, tag, endian, default=None):
    if tag not in entries: return default
    typ, cnt, raw, _ = entries[tag]
    fmt = {1:'B',3:'H',4:'I',8:'h',9:'i',13:'I'}.get(typ)
    if not fmt: return default
    try: return struct.unpack(endian + fmt*cnt, raw[:struct.calcsize(fmt)*cnt])
    except Exception: return default

def find_previews(data):
    """找所有 JPEG 压缩的预览: (pixels, width, height, offset, count, colorprofile)"""
    endian, ifds = read_ifds(data)
    found = []
    for off, label, e in ifds:
        comp = get_ints(e, 259, endian, (1,))[0]
        if comp != 7: continue
        w = get_ints(e, 256, endian, (0,))[0]
        h = get_ints(e, 257, endian, (0,))[0]
        offs = get_ints(e, 273, endian) or get_ints(e, 324, endian)
        cnts = get_ints(e, 279, endian) or get_ints(e, 325, endian)
        if not offs or not cnts: continue
        starts = [offs[0]]; counts = [cnts[0]]
        for (o, c) in zip(offs, cnts):
            if o < len(data) and data[o:o+2] == b'\xff\xd8':
                starts.append(o); counts.append(c)
        o = starts[0]; c = counts[0]
        if o == 0 or o + c > len(data): continue
        if data[o:o+2] != b'\xff\xd8': continue
        icc = None
        if 34675 in e:
            typ, cnt, raw, _ = e[34675]; icc = raw
        found.append((w*h, w, h, o, c, icc, label))
    found.sort(reverse=True)
    return found, endian, ifds

def jpeg_base_end(b):
    """返回 JPEG 第一帧(基础图像)结束位置，自动跳过 MPO 后续帧"""
    n = len(b); p = 2
    while p < n-1:
        if b[p] != 0xFF:
            p += 1; continue
        m = b[p+1]
        if m == 0xFF: p += 1; continue
        if m == 0xD8: p += 2; continue
        if m == 0xD9: return p+2
        if m == 0x01 or 0xD0 <= m <= 0xD7: p += 2; continue
        if p + 4 > n: break
        seg = struct.unpack('>H', b[p+2:p+4])[0]
        if m == 0xDA:  # SOS -> entropy data
            p = p + 2 + seg
            while p < n-1:
                if b[p] == 0xFF:
                    m2 = b[p+1]
                    if m2 == 0x00 or 0xD0 <= m2 <= 0xD7:
                        p += 2; continue
                    if m2 == 0xFF:
                        p += 1; continue
                    break
                p += 1
            continue
        p += 2 + seg
    return n

def strip_mpf(jpg):
    """删除 MPF APP2 索引段，使单帧 JPEG 兼容性更好"""
    if jpg[:2] != b'\xff\xd8': return jpg
    out = bytearray(b'\xff\xd8'); p = 2; n = len(jpg)
    while p < n:
        if jpg[p] != 0xFF:
            out += jpg[p:]; break
        m = jpg[p+1]
        if m == 0xDA:
            out += jpg[p:]; break
        seg = struct.unpack('>H', jpg[p+2:p+4])[0]
        if not (m == 0xE2 and jpg[p+4:p+8] == b'MPF\x00'):
            out += jpg[p:p+2+seg]
        p += 2 + seg
    return bytes(out)

def process(dng_path, outdir=None, make_srgb=True):
    data = open(dng_path, 'rb').read()
    found, endian, ifds = find_previews(data)
    if not found:
        print(f"[跳过] 没找到内嵌 JPG 预览: {dng_path}")
        return []
    px, w, h, off, cnt, ifd_icc, label = found[0]
    block = data[off:off+cnt]
    base = block[:jpeg_base_end(block)]
    jpg = strip_mpf(base)
    im = Image.open(io.BytesIO(jpg)); im.load()
    icc = im.info.get('icc_profile') or ifd_icc
    if icc is None:
        # 尝试 DNG 自带 ICC 或按 sRGB 处理
        print(f"  [提示] 预览无 ICC，按 sRGB 假设: {dng_path}")
    stem = os.path.splitext(os.path.basename(dng_path))[0]
    outdir = outdir or os.path.dirname(os.path.abspath(dng_path))
    os.makedirs(outdir, exist_ok=True)
    p3 = os.path.join(outdir, f"{stem}_手机原色_P3.jpg")
    open(p3, 'wb').write(jpg)
    icc_desc = ''
    if icc:
        try:
            prof = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            icc_desc = ImageCms.getProfileDescription(prof).strip()
        except Exception as e:
            print("  ICC 解析警告:", e)
    print(f"[OK] {dng_path}\n     预览 {w}x{h}，ICC: {icc_desc or '无'}\n     -> {p3}")
    outs = [p3]
    if make_srgb:
        try:
            src = Image.open(io.BytesIO(jpg)); src.load()
            src_icc = Image.open(io.BytesIO(jpg)).info.get('icc_profile')
            srgb = ImageCms.createProfile("sRGB")
            if src_icc:
                prof = ImageCms.ImageCmsProfile(io.BytesIO(src_icc))
                conv = ImageCms.profileToProfile(src, prof, srgb,
                        renderingIntent=ImageCms.Intent.PERCEPTUAL, outputMode='RGB')
            else:
                conv = src
            srgb_path = os.path.join(outdir, f"{stem}_手机原色_sRGB.jpg")
            conv.save(srgb_path, 'JPEG', quality=95, subsampling=0, optimize=True,
                      icc_profile=ImageCms.ImageCmsProfile(srgb).tobytes())
            print(f"     -> {srgb_path}")
            outs.append(srgb_path)
        except Exception as e:
            print("  sRGB 转换失败:", e)
    return outs

def main():
    ap = argparse.ArgumentParser(description="提取 DNG 内嵌手机渲染预览为 JPG")
    ap.add_argument('paths', nargs='+', help="DNG 文件或包含 DNG 的文件夹")
    ap.add_argument('-o', '--outdir', default=None, help="输出目录(默认与源文件同目录)")
    ap.add_argument('--no-srgb', action='store_true', help="只输出 P3 原样版")
    a = ap.parse_args()
    files = []
    for p in a.paths:
        if os.path.isdir(p):
            files += [os.path.join(p, f) for f in sorted(os.listdir(p)) if f.lower().endswith(('.dng', '.raw'))]
        elif os.path.isfile(p):
            files.append(p)
        else:
            print("找不到:", p)
    for f in files:
        process(f, a.outdir, not a.no_srgb)

if __name__ == '__main__':
    main()
