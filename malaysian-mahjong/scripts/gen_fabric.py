from pathlib import Path
import numpy as np
from PIL import Image
import math
ROOT = Path(__file__).resolve().parent.parent
rng=np.random.default_rng(7)
def save_normal(h, strength, path):
    dx=(np.roll(h,-1,axis=1)-np.roll(h,1,axis=1))*0.5
    dy=(np.roll(h,-1,axis=0)-np.roll(h,1,axis=0))*0.5
    nx=-dx*strength; ny=dy*strength; nz=np.ones_like(h)
    l=np.sqrt(nx*nx+ny*ny+nz*nz)
    n=np.stack([nx/l,ny/l,nz/l],axis=-1)
    img=((n*0.5+0.5)*255).clip(0,255).astype(np.uint8)
    Image.fromarray(img,"RGB").save(path)
    return dx,dy

# ---------------- felt ----------------
S=1024
y,x=np.mgrid[0:S,0:S].astype(np.float32)
col=(x//64).astype(int)                       # 16 herringbone columns
d=np.where(col%2==0,1.0,-1.0).astype(np.float32)
p=4.0
ph=2*math.pi*(x*d+y)/p
ridge=0.5+0.5*np.sin(ph)                      # 0..1 twisted yarn ridges
ridge=np.clip((ridge-0.15)/0.7,0,1)
# low frequency mottling (periodic)
mott=(np.sin(2*math.pi*x/S*3+0.7)*np.cos(2*math.pi*y/S*2+0.3)+np.sin(2*math.pi*(x+y)/S*5+1.1)*0.5)
mott=mott/1.5*0.45
fib=rng.normal(0,1,(S,S)).astype(np.float32)
fib=np.asarray(Image.fromarray(((fib*0.25+0.5).clip(0,1)*255).astype(np.uint8)).filter(__import__('PIL.ImageFilter',fromlist=['GaussianBlur']).GaussianBlur(0.7)),dtype=np.float32)/255.0-0.5
h=(ridge-0.5)+0.18*mott+0.55*fib
base=np.array([0.225,0.505,0.205],dtype=np.float32)   # sRGB felt green
shade=1.0+0.17*(ridge-0.5)+0.05*mott+0.16*fib
rgb=np.clip(base[None,None,:]*shade[:,:,None],0,1)
# slight hue shift in highlights
rgb[:,:,0]*= (1.0+0.06*(ridge-0.5)); rgb[:,:,2]*=(1.0-0.04*(ridge-0.5))
Image.fromarray((rgb*255).astype(np.uint8),"RGB").save(f"{ROOT}/assets/tex/felt_color.png")
save_normal(h,3.8,f"{ROOT}/assets/tex/felt_normal.png")

# ---------------- blue border fabric ----------------
S=512
y,x=np.mgrid[0:S,0:S].astype(np.float32)
ribx=np.sin(2*math.pi*x/4.0); riby=np.sin(2*math.pi*y/4.0)
h=0.30*ribx+0.30*riby+0.40*np.sin(2*math.pi*(x+y)/8.0)
fib=rng.normal(0,1,(S,S)).astype(np.float32)
fib=np.asarray(Image.fromarray(((fib*0.25+0.5).clip(0,1)*255).astype(np.uint8)).filter(__import__('PIL.ImageFilter',fromlist=['GaussianBlur']).GaussianBlur(0.6)),dtype=np.float32)/255.0-0.5
h=h+0.6*fib
base=np.array([0.105,0.24,0.60],dtype=np.float32)
shade=1.0+0.16*h
rgb=np.clip(base[None,None,:]*shade[:,:,None],0,1)
Image.fromarray((rgb*255).astype(np.uint8),"RGB").save(f"{ROOT}/assets/tex/blue_color.png")
save_normal(h,2.2,f"{ROOT}/assets/tex/blue_normal.png")
print("fabrics written")
