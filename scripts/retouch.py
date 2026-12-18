"""Transfer a donor's chroma only inside a user-approved mask."""
from pathlib import Path
from compose import material, mask, lock_tones, save_candidate, decode, colours, np
from production import check_file
from quality import bounds


def retouch(p,a):
    _,row=p.row(a.chapter,a.number)
    raw=material(check_file(p,row),"RGB")
    if np.ptp(raw,axis=2).max()>3:
        raise ValueError("局部套色需要黑白原稿")
    y=raw[:,:,0].copy()
    before=material(a.base,"RGB")
    if before.shape!=raw.shape or not np.array_equal(decode(before),y):
        raise ValueError("基图须为本页可还原原灰度的同尺寸套色图")
    replace=mask(a.mask,y.shape)
    if not replace.any() or replace.all():
        raise ValueError("请选择需要修色的局部，白色修改，黑色保护")
    src=Path(a.image).resolve(strict=True)
    donor=material(src,"RGB")
    h,w=y.shape
    x1,y1,x2,y2=0,0,w,h
    if a.box:
        x,t,u,v=a.box
        if not (0<=x<x+u<=100 and 0<=t<t+v<=100):
            raise ValueError("裁片位置需为左、上、宽、高百分数")
        x1,y1,x2,y2=bounds(a.box,(w,h))
    window=np.s_[y1:y2,x1:x2]
    cut=replace[window]
    if cut.sum()!=replace.sum():
        raise ValueError("修改蒙版超出裁片范围")
    base=y[window]
    if a.align:
        if min(*base.shape,*donor.shape[:2])<48:
            raise ValueError("配准需稍大的裁片，或使用等大已对齐的色稿")
        result=lock_tones(base,colours(base,donor))
    else:
        if donor.shape[:2]!=base.shape:
            raise ValueError("请使用等大供色图，或加 --align 配准")
        result=lock_tones(base,donor.astype('f')-base[:,:,None])
        good=decode(donor)==base
        result[good]=donor[good]
    after=before.copy()
    after[window][cut]=result[cut]
    if not np.array_equal(after[~replace],before[~replace]) or not np.array_equal(decode(after),y):
        raise ValueError("选区外或原稿灰度改变")
    info=save_candidate(p.job(a.chapter),a,src,y,after,donor)
    info.update(outside_unchanged=True,changed=int(np.any(after!=before,axis=2).sum()))
    if a.box:
        info["review"]=["请检查局部边缘及遮挡"]
    return info
