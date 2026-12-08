from fractions import Fraction
from pathlib import Path
import json
import threading

import numpy as np
from PIL import Image
import pytest

from app import ASPECTS
from downloader import Cancelled
from editor_io import save_export
from projection import make_frame,footprint,rays,render


@pytest.mark.parametrize('aspect',list(ASPECTS.values()))
def test_presets_have_exact_pixel_ratios_and_no_center_upscale(aspect):
    frame=make_frame((.375,.3,.625,.7),0,'rectilinear',(8192,4096),aspect)
    w,h=frame.dimensions(3840);ratio=Fraction(aspect).limit_denominator(1000)
    assert w*ratio.denominator==h*ratio.numerator
    assert 32<=w<=3840 and 32<=h<=4096
    assert w/(2*frame.half_width)<=4096/np.pi+1
    outline=footprint(frame)
    assert (outline[:,0]>=.375-1e-6).all() and (outline[:,0]<=.625+1e-6).all()
    assert (outline[:,1]>=.3-1e-6).all() and (outline[:,1]<=.7+1e-6).all()


def ray_color_panorama(w=1024,h=512):
    lon,lat=np.meshgrid((np.arange(w)+.5)/w*2*np.pi-np.pi,(np.arange(h)+.5)/h*np.pi-np.pi/2)
    directions=np.stack([np.cos(lat)*np.sin(lon),np.sin(lat),np.cos(lat)*np.cos(lon)],-1)
    return np.rint((directions+1)*127.5).astype(np.uint8)


def test_reprojection_orientation_and_selected_pixels_across_wrapped_seam():
    pixels=ray_color_panorama()
    # The overview has been rotated: this selection straddles the raw image seam.
    frame=make_frame((.4,.35,.6,.65),.5,'rectilinear',(1024,512),1.5)
    image=render(pixels,frame,150,100)
    center=np.asarray(image)[49:51,74:76].mean(axis=(0,1))
    np.testing.assert_allclose(center,[128,128,0],atol=1)
    # The output must be continuous rather than joining black/empty seam pixels.
    assert np.abs(np.diff(np.asarray(image).astype(float),axis=1)).max()<=3


def test_rectilinear_projection_keeps_a_real_straight_line_straight():
    # A plane through the viewpoint (constant x/z) represents a straight line.
    frame=make_frame((.375,.25,.625,.75),0,'rectilinear',(8192,4096),1.)
    y=np.linspace(-frame.half_height,frame.half_height,200)
    q=rays(frame,np.full_like(y,.3),y)
    np.testing.assert_allclose(q[:,0]/q[:,2],.3,atol=1e-12)


@pytest.mark.parametrize('mode,selection,aspect',[
    ('rectilinear',(.35,.1,.6,.45),1.),
    ('rectilinear',(.2,.55,.47,.9),2.5),
    ('panini',(.2,.25,.6,.75),2.35),
])
def test_tilted_and_wide_frames_stay_inside_selected_spherical_box(mode,selection,aspect):
    frame=make_frame(selection,.37,mode,(8192,4096),aspect)
    image=render(ray_color_panorama(),frame,250,round(250/aspect))
    assert image.size[0]==250


def test_very_wide_selection_is_rejected_instead_of_silently_cutting_content():
    with pytest.raises(ValueError,match='110'):make_frame((.1,.3,.6,.7),0,'rectilinear',(8192,4096),2.5)
    with pytest.raises(ValueError,match='160'):make_frame((0,.3,1,.7),0,'panini',(8192,4096),2.5)


@pytest.mark.parametrize('aspect',list(ASPECTS.values()))
def test_cylindrical_mode_keeps_presets_exact_and_rays_in_selected_area(aspect):
    frame=make_frame((.125,.2,.875,.8),.37,'cylindrical',(8192,4096),aspect)
    w,h=frame.dimensions(3840);ratio=Fraction(aspect).limit_denominator(1000)
    assert w*ratio.denominator==h*ratio.numerator
    image=render(ray_color_panorama(),frame,250,round(250/aspect))
    assert image.width==250
    bounds=footprint(frame)
    assert (bounds[:,0]>=.125).all() and (bounds[:,0]<=.875).all()
    assert (bounds[:,1]>=.2).all() and (bounds[:,1]<=.8).all()


def test_cylindrical_mode_keeps_a_270_degree_strip_without_pinhole_stretch():
    frame=make_frame((.125,.2,.875,.8),0,'cylindrical',(8192,4096),2.5)
    assert 269.99<frame.hfov<=270
    x=np.linspace(-frame.half_width,frame.half_width,500)
    q=rays(frame,x,np.full_like(x,.3))
    # Each equal horizontal step covers the same longitude, even beyond 180°.
    theta=np.unwrap(np.arctan2(q[:,0],q[:,2]))
    np.testing.assert_allclose(np.diff(theta),np.diff(x),atol=1e-12)
    np.testing.assert_allclose(np.hypot(q[:,0],q[:,2]),1.,atol=1e-12)
    with pytest.raises(ValueError,match='300'):make_frame((0,.1,1,.9),0,'cylindrical',(8192,4096),2.5)


def test_cylindrical_off_center_vertical_crop_and_png_metadata(tmp_path):
    frame=make_frame((.15,.35,.85,.85),.5,'cylindrical',(2048,1024),2.5)
    image=Image.fromarray(ray_color_panorama(2048,1024))
    folder,info=save_export(image,{},tmp_path,frame=frame,max_width=3840)
    assert info['projection']=='cylindrical' and info['vertical_offset_tangent']>0
    with Image.open(folder/'photo.png') as photo:assert photo.width*2==photo.height*5
    assert info['all_output_rays_inside_selection']


def test_final_export_uses_original_pixels_and_selection_not_360(tmp_path):
    image=Image.new('RGB',(2048,1024),(40,90,130))
    frame=make_frame((.38,.3,.62,.7),0,'rectilinear',image.size,2.5)
    folder,report=save_export(image,dict(pano_id='exact',date='2025-09'),tmp_path,frame=frame,max_width=3840)
    with Image.open(folder/'photo.png') as photo:
        w,h=photo.size;assert w==h*2.5
        np.testing.assert_allclose(np.asarray(photo),np.full((h,w,3),[40,90,130]),atol=1)
    info=json.loads((folder/'photo.json').read_text())
    assert info['source']['pano_id']=='exact' and info['horizontal_fov_degrees']<110
    assert info['all_output_rays_inside_selection'] and info['generative_ai_used'] is False
    assert not (folder/'panorama.png').exists() and not (folder/'cubemap').exists()
    cancel=threading.Event();cancel.set()
    with pytest.raises(Cancelled):save_export(image,{},tmp_path,frame=frame,cancel=cancel)
    assert not list(tmp_path.glob('.partial_*'))
