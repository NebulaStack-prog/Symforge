from __future__ import annotations
import numpy as np
from PIL import Image, ImageOps
from .model import Grid, Layer, MAX_FRAMES

RAMP = ' .,:;irsXA253hMHGS#9B&@'
REFERENCE_RAMP = ' ' + ''.join(chr(i) for i in range(33, 127))

def _fit_rgba(image, width, height, fit):
    image = ImageOps.exif_transpose(image).convert('RGBA')
    if not fit:
        return image.resize((width, height), Image.Resampling.LANCZOS)
    image = ImageOps.contain(image, (width, height), Image.Resampling.LANCZOS)
    canvas = Image.new('RGBA', (width, height))
    canvas.paste(image, ((width-image.width)//2, (height-image.height)//2))
    return canvas


def _detailed(image, grid, ramp, contrast, brightness, invert, fit, cell_w, cell_h, font):
    from .render import glyph_atlas
    rows, cols = grid.chars.shape

    w, h = 8, max(5, min(16, round(8 * cell_h / cell_w)))
    pixels = np.asarray(_fit_rgba(image, cols*w, rows*h, fit))
    codes = np.array(list(dict.fromkeys(ord(c) for c in ramp)), dtype=np.uint8)
    masks = glyph_atlas(font, w, h)[codes-32].reshape(len(codes), -1).astype(np.float32)/255
    coverage = masks.mean(1)
    centered = masks - coverage[:, None]
    energy = np.sum(centered**2, axis=1)
    norm = centered / np.sqrt(np.maximum(energy[:, None], 1e-6))
    lum_weights = np.array([.2126, .7152, .0722], dtype=np.float32)
    for first in range(0, rows, 8):
        last = min(rows, first+8)
        blocks = pixels[first*h:last*h].reshape(last-first,h,cols,w,4).transpose(0,2,1,3,4).reshape(-1,h*w,4)
        a = blocks[:,:,3].astype(np.float32)/255
        rgb = np.clip((blocks[:,:,:3].astype(np.float32)-127.5)*contrast+127.5+255*brightness,0,255)

        mean = (rgb*a[...,None]).sum(1)/np.maximum(a.sum(1,keepdims=True),1e-6)
        rgb = rgb*a[...,None]+mean[:,None,:]*(1-a[...,None])
        local = (rgb-rgb.mean(1,keepdims=True))/255
        # Compare actual glyph shapes in all RGB channels, including isoluminant edges.
        corr = np.einsum('npc,kp->nkc',local,norm,optimize=False)
        level = mean @ lum_weights / 255
        target = .09+.24*(1-level if invert else level)
        score = np.sum(corr*corr,axis=2) - .025*np.abs(coverage[None,:]-target[:,None])
        index = score.argmax(1)
        # Uniform areas should not acquire a bright artificial character grid.
        flat = (np.ptp(rgb,axis=1).max(1)<10) | (a.sum(1)<1e-6)
        if 32 in codes:
            index[flat] = np.flatnonzero(codes==32)[0]
        mask = masks[index]
        weight = mask.mean(1)
        mc = mask-weight[:,None]
        delta = np.einsum('np,npc->nc',mc,rgb,optimize=False)/(energy[index,None]+.45)
        delta[flat] = 0
        bg = np.clip(mean-weight[:,None]*delta,0,255)
        fg = np.clip(mean+(1-weight[:,None])*delta,0,255)
        shape = (last-first,cols)
        grid.chars[first:last] = codes[index].reshape(shape)
        grid.bg[first:last] = np.rint(bg).astype(np.uint8).reshape(*shape,3)
        grid.fg[first:last] = np.rint(fg).astype(np.uint8).reshape(*shape,3)
        grid.alpha[first:last] = np.rint(a.mean(1)*255).astype(np.uint8).reshape(shape)
    return grid


def convert(image: Image.Image, cols: int, rows: int, ramp: str=RAMP, mode='color', contrast=1., brightness=0., invert=False, fit=True, background=(0,0,0), cell_w=8, cell_h=12, font='DejaVuSansMono.ttf') -> Grid:
    if mode=='reference':
        return reference_ascii(image,cols,rows,contrast=contrast,brightness=brightness,fit=fit,cell_w=cell_w,cell_h=cell_h,font=font)
    if not ramp or any(not 32<=ord(c)<=126 for c in ramp):
        raise ValueError('Use printable ASCII characters')
    if mode not in ('detail','color','mono','green'):
        raise ValueError('Unknown conversion mode')
    g=Grid.blank(cols,rows)
    if mode=='detail':
        return _detailed(image,g,ramp,contrast,brightness,invert,fit,cell_w,cell_h,font)
    image=_fit_rgba(image,cols*cell_w,rows*cell_h,True) if fit else ImageOps.exif_transpose(image).convert("RGBA")
    a=np.asarray(image.resize((cols,rows),Image.Resampling.BOX),dtype=np.uint8)
    rgb=a[:,:,:3].astype(np.float32)
    rgb=np.clip((rgb-127.5)*contrast+127.5+brightness*255,0,255)
    lum=rgb@np.array([.2126,.7152,.0722],np.float32)/255
    idx=np.rint((1-lum if invert else lum)*(len(ramp)-1)).astype(np.int32)
    g.chars[:]=np.frombuffer(ramp.encode('ascii'),np.uint8)[idx]
    if mode=='mono': g.fg[:]=255
    elif mode=='green': g.fg[:]=(95,255,140)
    else: g.fg[:]=rgb.astype(np.uint8)
    g.bg[:]=background; g.alpha[:]=a[:,:,3]
    return g


def _dimensions(w, h, cols, cell_w, cell_h, max_rows=250):
    if w<=0 or h<=0 or cols<=0:
        raise ValueError('Invalid source dimensions')
    return cols, max(8,min(max_rows,100_000//cols,round(cols*cell_w*h/(cell_h*w))))


def image_dimensions(image, cols, cell_w=8, cell_h=12, max_rows=250):
    w,h = ImageOps.exif_transpose(image).size
    return _dimensions(w,h,cols,cell_w,cell_h,max_rows)


def motion_dimensions(path, cols, cell_w=8, cell_h=12):
    from pathlib import Path
    if Path(path).suffix.lower()=='.gif':
        with Image.open(path) as im:
            return image_dimensions(im,cols,cell_w,cell_h)
    import cv2
    cap=cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError('Cannot open video')
        w,h=cap.get(cv2.CAP_PROP_FRAME_WIDTH),cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        if not np.isfinite(w) or not np.isfinite(h) or min(w,h)<=0:
            ok,frame=cap.read()
            if not ok:
                raise ValueError('No video frames')
            h,w=frame.shape[:2]
        return _dimensions(w,h,cols,cell_w,cell_h)
    finally:
        cap.release()


def reference_ascii(image: Image.Image, cols: int, rows: int, *, contrast=1., brightness=0., fit=False, cell_w=8, cell_h=12, font='DejaVuSansMono.ttf') -> Grid:
    # Approximate rasterized ASCII artwork by matching real printable glyphs.
    # This is not OCR and does not guarantee recovery of the original text.
    return _detailed(image,Grid.blank(cols,rows),REFERENCE_RAMP,contrast,brightness,False,fit,cell_w,cell_h,font)


def import_video(path, cols, rows, sample_fps=12, max_frames=MAX_FRAMES, progress=lambda i,n:None, cancel=lambda:False, **kwargs):
    import cv2
    sample_fps=min(30,max(1,float(sample_fps)))
    cap=cv2.VideoCapture(str(path))
    if not cap.isOpened(): raise ValueError('Cannot open video')
    frames=[]
    try:
        fps=cap.get(cv2.CAP_PROP_FPS) or sample_fps
        if not np.isfinite(fps) or fps<=0: fps=sample_fps
        actual=min(fps,sample_fps); next_at=0.; i=0
        limit=min(max_frames,MAX_FRAMES,max(1,96*1024*1024//(cols*rows*8)))
        while len(frames)<limit:
            if cancel(): raise InterruptedError('Import cancelled')
            ok,frame=cap.read()
            if not ok: break
            if i/fps+1e-8>=next_at:
                frames.append(convert(Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)),cols,rows,**kwargs)); next_at+=1/actual
                progress(len(frames),limit)
            i+=1
    finally: cap.release()
    if not frames: raise ValueError('No video frames')
    return Layer('Video',frames[0].copy(),frames=frames,source_fps=actual)

def import_gif(path, cols, rows, sample_fps=12, progress=lambda i,n:None, cancel=lambda:False, **kwargs):
    from PIL import ImageSequence
    sample_fps=min(30,max(1,float(sample_fps)))
    frames=[]; elapsed=0.; next_at=0.
    limit=min(MAX_FRAMES,max(1,96*1024*1024//(cols*rows*8)))
    with Image.open(path) as im:
        for frame in ImageSequence.Iterator(im):
            if cancel(): raise InterruptedError('Import cancelled')
            elapsed+=max(10,frame.info.get('duration',100))/1000
            if next_at<elapsed and len(frames)<limit:
                grid=convert(frame.copy(),cols,rows,**kwargs)
                while next_at<elapsed and len(frames)<limit:
                    if cancel(): raise InterruptedError('Import cancelled')
                    frames.append(grid); next_at+=1/sample_fps
                    progress(len(frames),limit)
            if len(frames)>=limit: break
    if not frames: raise ValueError('No GIF frames')
    return Layer('GIF',frames[0].copy(),frames=frames,source_fps=sample_fps)
