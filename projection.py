"""Source-only rectangular selections reprojected as ordinary photographs."""
from dataclasses import dataclass
from fractions import Fraction
import math
import threading

import numpy as np
from PIL import Image

from downloader import Cancelled, check_cancel


LUT = np.arange(256, dtype=np.float32)/255
LUT = np.where(LUT <= .04045, LUT/12.92, ((LUT+.055)/1.055)**2.4)


@dataclass(frozen=True)
class Frame:
    selection: tuple
    offset: float
    projection: str
    yaw: float
    pitch: float
    half_width: float
    half_height: float
    source_size: tuple
    vertical_offset: float = 0.

    @property
    def aspect(self):return self.half_width/self.half_height

    @property
    def hfov(self):
        if self.projection=='cylindrical':return math.degrees(2*self.half_width)
        return math.degrees(2*math.atan(self.half_width) if self.projection=='rectilinear' else 4*math.atan(self.half_width/2))

    def dimensions(self,max_width):
        # Limit center pixel density to the preserved original, including pitch.
        w,h=self.source_size
        density=min(w/(2*math.pi)/max(.1,math.cos(self.pitch)),h/math.pi)
        if self.projection=='cylindrical':density=min(w/(2*math.pi),h/math.pi/(1+self.vertical_offset**2))
        width=min(int(max_width),int(2*density*self.half_width))
        ratio=Fraction(self.aspect).limit_denominator(1000)
        scale=min(width//ratio.numerator,4096//ratio.denominator)
        width,height=scale*ratio.numerator,scale*ratio.denominator
        if min(width,height)<32:raise ValueError('선택 영역이 너무 작습니다. 조금 더 넓게 선택하세요.')
        return width,height


def rotation(yaw,pitch):
    # CV down-positive pitch; local forward points at the selection center.
    cy,sy,cp,sp=math.cos(yaw),math.sin(yaw),math.cos(pitch),math.sin(pitch)
    return np.array([[cy,-sy*sp,sy*cp],[0,cp,sp],[-sy,-cy*sp,cy*cp]])


def rays(frame,x,y):
    x,y=np.broadcast_arrays(x,y)
    if frame.projection=='rectilinear':
        q=np.stack([x,y,np.ones_like(x)],-1)
    elif frame.projection=='cylindrical':
        # Level cylinder: longitude is linear across the image, with independent
        # vertical crop. Do not tilt the whole cylinder around a pinhole camera.
        q=np.stack([np.sin(x),y+frame.vertical_offset,np.cos(x)],-1)
    else:
        theta=2*np.arctan(x/2)
        q=np.stack([np.sin(theta),y*(1+np.cos(theta))/2,np.cos(theta)],-1)
    return q@rotation(frame.yaw,frame.pitch).T


def spherical(frame,q):
    lon=np.arctan2(q[...,0],q[...,2])
    delta=(lon-frame.yaw+np.pi)%(2*np.pi)-np.pi
    lat=np.arctan2(q[...,1],np.hypot(q[...,0],q[...,2]))
    return delta,lat


def make_frame(selection,offset,projection,source_size,aspect=None):
    values=np.asarray([*selection,offset],dtype=float)
    if len(selection)!=4 or not np.isfinite(values).all():raise ValueError('선택 영역이 올바르지 않습니다.')
    u0,v0,u1,v1=selection
    if not (0<=u0<u1<=1 and 0<=v0<v1<=1):raise ValueError('사진 안에서 영역을 선택하세요.')
    if projection not in {'rectilinear','panini','cylindrical'}:raise ValueError('보정 방식을 선택하세요.')
    span=(u1-u0)*360
    limit={'rectilinear':110,'panini':160,'cylindrical':300}[projection]
    if span>limit:
        suffix=' 또는 가로로 길게 옵션을 선택하세요.' if projection!='cylindrical' else '.'
        raise ValueError(f'선택한 가로 범위는 {span:.0f}°입니다. {limit}° 이하로 줄여 주세요'+suffix)
    lat0,lat1=(v0-.5)*np.pi,(v1-.5)*np.pi
    vertical_limit=150 if projection=='cylindrical' else 110
    if math.degrees(lat1-lat0)>vertical_limit:raise ValueError(f'하늘과 땅을 조금 줄여 세로 범위를 {vertical_limit}° 이하로 선택하세요.')
    yaw=(((u0+u1)/2+offset)*2*np.pi-np.pi+np.pi)%(2*np.pi)-np.pi
    pitch=(lat0+lat1)/2
    if abs(pitch)>math.radians(75):raise ValueError('천정이나 바닥 끝보다 수평선 쪽을 선택하세요.')
    half_lon=math.radians(span/2)
    if projection=='cylindrical':
        if max(abs(lat0),abs(lat1))>=math.radians(89):raise ValueError('천정과 바닥 끝을 조금 제외해 주세요.')
        offset_y=(math.tan(lat0)+math.tan(lat1))/2
        hx,hy=half_lon,(math.tan(lat1)-math.tan(lat0))/2
        if aspect is not None:
            if not math.isfinite(aspect) or not 1<=aspect<=2.5:raise ValueError('화면비는 1:1부터 2.5:1까지 선택하세요.')
            if hx/hy>aspect:hx=hy*aspect
            else:hy=hx/aspect
        return Frame(tuple(selection),offset,projection,yaw,0.,hx*(1-1e-6),hy*(1-1e-6),tuple(source_size),offset_y)
    hx=(math.tan(half_lon) if projection=='rectilinear' else 2*math.tan(half_lon/2))*max(.1,math.cos(pitch))
    hy=math.tan((lat1-lat0)/2)
    if aspect is not None:
        if not math.isfinite(aspect) or not 1<=aspect<=2.5:raise ValueError('화면비는 1:1부터 2.5:1까지 선택하세요.')
        if hx/hy>aspect:hx=hy*aspect
        else:hy=hx/aspect
    frame=Frame(tuple(selection),offset,projection,yaw,pitch,hx,hy,tuple(source_size))
    # Fit the photograph within the selected spherical box. Rotation changes
    # corner coverage, so the actual footprint is previewed on the source too.
    t=np.linspace(-1,1,257)
    bx=np.r_[t,t,np.full_like(t,-1),np.full_like(t,1)]
    by=np.r_[np.full_like(t,-1),np.full_like(t,1),t,t]
    def inside(scale):
        lon,lat=spherical(frame,rays(frame,bx*hx*scale,by*hy*scale))
        return bool((np.abs(lon)<=half_lon+1e-12).all() and (lat>=lat0-1e-12).all() and (lat<=lat1+1e-12).all())
    low,high=0.,1.
    for _ in range(36):
        mid=(low+high)/2
        if inside(mid):low=mid
        else:high=mid
    scale=low*(1-1e-6)
    return Frame(tuple(selection),offset,projection,yaw,pitch,hx*scale,hy*scale,tuple(source_size))


def footprint(frame):
    t=np.linspace(-1,1,100)
    x=np.r_[t,np.ones_like(t),t[::-1],-np.ones_like(t)]*frame.half_width
    y=np.r_[-np.ones_like(t),t,np.ones_like(t),t[::-1]]*frame.half_height
    lon,lat=spherical(frame,rays(frame,x,y))
    center=(frame.selection[0]+frame.selection[2])/2
    return np.column_stack([center+lon/(2*np.pi),lat/np.pi+.5])


def render(pixels,frame,width,height,cancel=None):
    if type(width)is not int or type(height)is not int or min(width,height)<16 or width*height>32_000_000:
        raise ValueError('지원하지 않는 출력 크기입니다.')
    cancel=cancel or threading.Event()
    pixels=np.asarray(pixels)
    h,w=pixels.shape[:2]
    output=np.empty((height,width,3),np.uint8)
    lat0,lat1=(frame.selection[1]-.5)*np.pi,(frame.selection[3]-.5)*np.pi
    half_lon=(frame.selection[2]-frame.selection[0])*np.pi
    for start in range(0,height,32):
        check_cancel(cancel);stop=min(height,start+32)
        x,y=np.meshgrid(((np.arange(width)+.5)/width*2-1)*frame.half_width,((np.arange(start,stop)+.5)/height*2-1)*frame.half_height)
        q=rays(frame,x,y);delta,lat=spherical(frame,q)
        if (np.abs(delta)>half_lon+1e-8).any() or (lat<lat0-1e-8).any() or (lat>lat1+1e-8).any():
            raise ValueError('선택 경계를 벗어납니다. 영역을 수평선 쪽으로 조금 조정해 주세요.')
        lon=np.arctan2(q[...,0],q[...,2])
        u=(lon/(2*np.pi)+.5)*w-.5
        v=np.clip((lat/np.pi+.5)*h-.5,0,h-1)
        x0,y0=np.floor(u).astype(np.int64),np.floor(v).astype(np.int64)
        dx,dy=(u-x0)[...,None],(v-y0)[...,None]
        x1,y1=(x0+1)%w,np.minimum(y0+1,h-1);x0%=w
        linear=(LUT[pixels[y0,x0]]*(1-dx)+LUT[pixels[y0,x1]]*dx)*(1-dy)+(LUT[pixels[y1,x0]]*(1-dx)+LUT[pixels[y1,x1]]*dx)*dy
        srgb=np.where(linear<=.0031308,linear*12.92,1.055*linear**(1/2.4)-.055)
        output[start:stop]=np.rint(np.clip(srgb,0,1)*255).astype(np.uint8)
    return Image.fromarray(output)


def report(frame,width,height):
    return dict(projection=frame.projection,selection_uv=list(frame.selection),overview_offset_turns=frame.offset,
                yaw_pano_degrees=math.degrees(frame.yaw),pitch_down_degrees=math.degrees(frame.pitch),
                horizontal_fov_degrees=frame.hfov,width=width,height=height,
                camera_half_width=frame.half_width,camera_half_height=frame.half_height,
                vertical_offset_tangent=frame.vertical_offset,
                all_output_rays_inside_selection=True,source_size=list(frame.source_size),
                generative_ai_used=False,inpainting_used=False,
                edge_adjustment='Inscribed photograph; the actual footprint is shown in gold on the panorama')
