"""配准生图色度，保留原页灰阶、排版和线条。仅用于用户允许的本地原稿合成。"""
from pathlib import Path
import tempfile
import os
import cv2 as cv
import numpy as np
from PIL import Image, ImageOps
from project import digest, inside

cv.setNumThreads(2)

def decode(rgb):
    lo=rgb.min(2).astype(np.int32)
    span=rgb.max(2).astype(np.int32)-lo
    return ((255*lo+(255-span)//2)//np.maximum(1,255-span)).astype(np.uint8)
def lut():
    # 对每个原始灰度，求可无损恢复原值的通道跨度和下界。
    y,d = np.mgrid[0:256,0:152].astype(np.int32)
    lo=(y*(255-d)+127)//255
    ok=((255*lo+(255-d)//2)//(255-d))==y
    valid=np.maximum.accumulate(np.where(ok,d,0),axis=1)
    return valid,lo[y,valid]
LUT,LOW=lut()
def lock_tones(Y,C):
    # 输入只含色差，不带重绘的亮度、边界、字形或明暗细节
    C=C-C.min(2)[:,:,None]
    width=C.max(2)
    desired=np.rint(np.minimum(151,width)).astype(np.uint8)
    span=LUT[Y,desired]
    lo=LOW[Y,desired]
    diff=np.rint(C*(span.astype(np.float32)/np.maximum(.1,width))[:,:,None]).astype(np.int16)
    res=(diff+lo[:,:,None]).astype(np.uint8)
    assert np.array_equal(decode(res),Y)
    return res
def image_float(rgb):
    return cv.cvtColor(rgb,cv.COLOR_RGB2GRAY)
def align(Y,src):
    h,w=Y.shape
    size=(w,h)
    sm=(w//2,h//2)
    a=cv.resize(Y,sm,interpolation=cv.INTER_AREA)
    b=cv.resize(image_float(src),sm,interpolation=cv.INTER_AREA)
    def norm(im):
        return cv.createCLAHE(2.0,(12,18)).apply(cv.GaussianBlur(im,(5,5),1.0))
    flow=cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(norm(a),norm(b),None)
    flow=cv.GaussianBlur(np.clip(flow,-16,16),(0,0),2.6)
    flow=cv.resize(flow,size)*2
    flow[:,:,0]+=np.arange(w,dtype=np.float32)
    flow[:,:,1]+=np.arange(h,dtype=np.float32)[:,None]
    return cv.remap(cv.resize(src,size,interpolation=cv.INTER_CUBIC),flow,None,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
def sharp_align(y,src):
    # 首轮对齐版面，次轮对齐边线，取色时不使用彩稿文字及灰度。
    h,w=y.shape
    reg=align(y,src)
    def contour(a):
        p=cv.GaussianBlur(a,(3,3),.65)
        low=cv.GaussianBlur(p,(0,0),5.0)
        return np.clip((p.astype('f')-low)*1.7+128,0,255).astype('uint8')
    flow=cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(contour(y),contour(image_float(reg)),None)
    flow=cv.GaussianBlur(np.clip(flow,-8,8),(0,0),1.65)
    flow[:,:,0]+=np.arange(w,dtype='f')
    flow[:,:,1]+=np.arange(h,dtype='f')[:,None]
    reg=cv.remap(reg,flow,None,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
    z=reg.astype('f')
    C=z-z.mean(2,keepdims=True)
    # 抑制源图微粒与网点带来的色差起伏
    C=cv.bilateralFilter(C,7,18,4)
    return C

def colours(y, src):
    C = sharp_align(y, src)
    span = np.ptp(C, axis=2)
    strength = np.clip((span-2)/5, 0, 1)*(.07+.93*np.clip((y.astype('f')-4)/105, 0, 1))
    strength *= 1-.25*np.clip((span-75)/70, 0, 1)
    return C*strength[:,:,None]


def material(path, mode):
    with Image.open(path) as im:
        return np.array(ImageOps.exif_transpose(im).convert(mode))


def mask(path, shape):
    m = material(path, 'L')
    if m.shape != shape:
        raise ValueError('遮罩要与原稿同尺寸')
    return m >= 128


def candidate(p, a, original):
    job = p.job(a.chapter)
    src = Path(a.image).resolve(strict=True)
    ref = material(original, 'RGB')
    if np.ptp(ref, axis=2).max() > 3:
        raise ValueError('本步骤只适用于黑白底稿。彩色原页请单独处理。')
    y = ref[:,:,0].copy()
    rgb = material(src, 'RGB')
    h,w = y.shape
    if min(*y.shape,*rgb.shape[:2]) < 48:
        raise ValueError('图像太小，无法配准')
    if np.ptp(rgb,axis=2).max() < 8:
        raise ValueError('没有检测到彩色色稿')
    C = colours(y, rgb)
    exact = None
    if a.keep:
        previous = material(a.keep[0], 'RGB')
        if previous.shape != ref.shape:
            raise ValueError('保留局部的参照图须与原稿同尺寸')
        m = mask(a.keep[1], y.shape)
        C[m] = previous[m].astype('f') - y[m,None]
        # 与同一底稿兼容的已核准色层直接保留，避免高饱和虹膜因常规色差上限而变淡。
        exact = m & (decode(previous) == y)
    if a.protect:
        paper = mask(a.protect,y.shape)
        C[paper] = 0
        if exact is not None:
            exact &= ~paper
    res = lock_tones(y, C)
    if exact is not None:
        res[exact] = previous[exact]
    assert np.array_equal(decode(res),y)
    return save_candidate(job, a, src, y, res, rgb)


def save_candidate(job, a, src, y, res, rgb):
    h,w=y.shape
    directory = inside(job, job/'分色候选')
    directory.mkdir(exist_ok=True)
    if a.output:
        target = Path(a.output)
        dst = inside(directory, target if target.is_absolute() else directory / target)
        if dst.suffix.lower() != '.png':
            raise ValueError('候选文件必须是 PNG')
    else:
        fd, name = tempfile.mkstemp(prefix='%04d-' % a.number, suffix='.png', dir=str(directory))
        os.close(fd)
        dst = Path(name)
    with dst.open('xb' if a.output else 'wb') as f:
        Image.fromarray(res).save(f, format='PNG', compress_level=2)
    saved = material(dst, 'RGB')
    if saved.shape != res.shape or not np.array_equal(decode(saved), y):
        raise ValueError('输出尺寸或灰阶校验失败')
    ar = abs((rgb.shape[1]*h)/(rgb.shape[0]*w)-1)
    return dict(candidate=str(dst), size=[w,h], gray_match=True, input_sha256=digest(src),
                review=['色稿比例相差超过 5%，请重点复核边缘和分格'] if ar>.05 else [])

