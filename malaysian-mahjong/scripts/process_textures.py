import math, subprocess, os, shutil, tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter, ImageEnhance
ROOT = Path(__file__).resolve().parent.parent
SRC = str(ROOT / "references" / "reference.jpg")
OUT = str(ROOT / "assets" / "faces")
TMP = tempfile.mkdtemp(prefix="mahjong-faces-")
os.makedirs(OUT, exist_ok=True)
# name: (ox, oy, scale, (cx, cy), w, h, rot_deg)
tiles = {
 "autumn":  (30,1060,2,(177,196),172,164,-5.0),
 "mouse":   (30,1060,2,(381,190),182,163,-4.5),
 "fei":     (30,1060,2,(575,176),184,166,-2.0),
 "flower4": (30,1060,2,(753,166),180,170,-1.5),
 "cat":     (470,1060,2,(613,148),184,176,2.0),
 "summer":  (470,1060,2,(800,142),186,182,3.0),
 "orchid2": (890,1060,2,(168,106),188,200,3.0),
 "plum1":   (890,1060,2,(535,96),184,200,3.0),
 "winter":  (890,1060,2,(726,92),178,194,5.5),
 "gongzai": (30,1060,2,(695,391),182,174,1.0),
}
W,H=460,660
TW,TH=560,800
IVORY=np.array([247,244,235],dtype=np.float32)/255.0

def enhance(q):
    q=np.clip(q,0,1)
    lum=q.mean(axis=2,keepdims=True)
    q=np.clip(lum+(q-lum)*1.18,0,1)
    q=np.where(q>0.97, 1.0-0.03*((1.0-q)/0.03), q)   # keep paper clean
    q=np.clip(q,0,1)**1.28
    return q
for name,(ox,oy,sc,(cx,cy),w,h,rot) in tiles.items():
    th=math.radians(rot); c,s=math.cos(th),math.sin(th)
    pts=[(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]
    q=[(ox+(cx+px*c-py*s)/sc, oy+(cy+px*s+py*c)/sc) for px,py in pts]
    dst=[(0,0),(W-1,0),(W-1,H-1),(0,H-1)]
    args=" ".join(f"{sx:.2f},{sy:.2f} {dx},{dy}" for (sx,sy),(dx,dy) in zip(q,dst))
    raw=f"{TMP}/{name}.png"
    subprocess.run(["magick",SRC,"-alpha","set","-virtual-pixel","white","-define",f"distort:viewport={W}x{H}+0+0","-distort","Perspective",args,"+repage",raw],check=True)
    im=Image.open(raw).convert("RGB")
    a=np.asarray(im,dtype=np.float32)/255.0
    # local paper-white estimate: per-channel morphological max then blur
    bg=np.empty_like(a)
    for ch in range(3):
        m=Image.fromarray((a[:,:,ch]*255).astype(np.uint8)).filter(ImageFilter.MaxFilter(31)).filter(ImageFilter.GaussianBlur(22))
        bg[:,:,ch]=np.asarray(m,dtype=np.float32)/255.0
    bg=np.clip(bg,0.45,1.0)
    p=np.clip(a/bg,0,1.0)
    # deepen inks, keep paper clean
    p=enhance(p)
    out=p*IVORY
    o=Image.fromarray((np.clip(out,0,1)*255).astype(np.uint8))
    # inset crop drops edge slivers from the photo quad, then upscale
    w,h=o.size; ins=14
    o=o.crop((ins,ins,w-ins,h-ins)).resize((TW,TH),Image.LANCZOS)
    o=o.filter(ImageFilter.UnsharpMask(radius=2.2,percent=95,threshold=2))
    o.save(f"{OUT}/face_{name}.png")
    print("processed",name)

# ---- vector faces (CC0 artwork, samoheen/mahjong-tiles/malaysia/svg) ----
vec={"green_dragon":"02-green-dragon","circles_2":"18-circles-2","circles_5":"21-circles-5","circles_6":"22-circles-6","circles_9":"25-circles-9"}
svgdir = str(ROOT / "references" / "mahjong-tiles" / "malaysia" / "svg")
for name,f in vec.items():
    t=f"{TMP}/vec_{name}.png"
    subprocess.run(["resvg",f"{svgdir}/{f}.svg",t,"-w",str(TW),"-h",str(TH)],check=True)
    im=Image.open(t).convert("RGBA")
    if name=="circles_9":
        im=im.transpose(Image.FLIP_TOP_BOTTOM)  # match photo: black top / red middle / green bottom
    base=Image.new("RGBA",(TW,TH),(247,244,235,255))
    base.alpha_composite(im)
    arr=np.asarray(base.convert("RGB"),dtype=np.float32)/255.0
    q=np.clip(arr/IVORY[None,None,:],0,1.001)
    q=np.clip(q,0,1)
    lum=q.mean(axis=2,keepdims=True)
    q=np.clip(lum+(q-lum)*1.12,0,1)**1.30
    out=np.clip(q*IVORY[None,None,:],0,1)
    Image.fromarray((out*255).astype(np.uint8)).save(f"{OUT}/face_{name}.png")
    print("vector",name)

shutil.rmtree(TMP, ignore_errors=True)
