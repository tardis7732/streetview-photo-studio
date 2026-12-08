from pathlib import Path
from types import SimpleNamespace
import threading

import numpy as np
from PIL import Image
import pytest

import downloader as d

PID='HBBZcjgPHcl7oC5i3_2Mbg'


@pytest.mark.parametrize('url',[
    f'https://www.google.com/maps/@35,139,4a/data=!3m7!1e1!3m5!1s{PID}!2e0!7i16384!8i8192',
    f'https://www.google.com/maps/@?api=1&map_action=pano&pano={PID}',
    f'https://maps.google.co.kr/?panoid={PID}',
    f'[link](https://www.google.com/maps/@35,139/data=%213m5%211s{PID}%212e0)',
])
def test_link_keeps_exact_physical_capture_id(url):
    assert d.parse_link(url).pano_id==PID


@pytest.mark.parametrize('url',['https://www.google.com/maps/@35,139,15z','https://google.com.evil.example/?pano='+PID,'hello','file:///C:/private'])
def test_missing_capture_or_foreign_url_never_falls_back_to_nearest(url):
    with pytest.raises(ValueError):d.parse_link(url)


def test_short_url_resolution_and_destination_validation():
    class Session:
        def get(self,url,**kwargs):
            return SimpleNamespace(status_code=302,headers={'Location':f'https://www.google.com/maps/@?pano={PID}'},raise_for_status=lambda:None)
    assert d.parse_link('https://maps.app.goo.gl/abc',session=Session()).pano_id==PID
    class Foreign(Session):
        def get(self,url,**kwargs):
            return SimpleNamespace(status_code=302,headers={'Location':'https://elsewhere.example/?pano='+PID},raise_for_status=lambda:None)
    with pytest.raises(ValueError):d.parse_link('https://maps.app.goo.gl/abc',session=Foreign())


def test_cube_axis_orientation_pixels_and_cancel(tmp_path):
    # Encode each spherical ray as RGB; a flipped pole or face becomes visible.
    w,h=512,256
    lon,lat=np.meshgrid((np.arange(w)+.5)/w*2*np.pi-np.pi,(np.arange(h)+.5)/h*np.pi-np.pi/2)
    rays=np.stack([np.cos(lat)*np.sin(lon),np.sin(lat),np.cos(lat)*np.cos(lon)],-1)
    image=Image.fromarray(np.rint((rays+1)*127.5).astype(np.uint8))
    frames=d.export_cube(image,tmp_path,32,lambda *args:None,threading.Event())
    expected={'front':[128,128,255],'back':[128,128,0],'right':[255,128,128],'left':[0,128,128],'up':[128,0,128],'down':[128,255,128]}
    for frame in frames:
        with Image.open(tmp_path/(frame['face']+'.png')) as im:
            center=np.asarray(im)[15:17,15:17].mean(axis=(0,1))
            np.testing.assert_allclose(center,expected[frame['face']],atol=1)
    cancel=threading.Event();cancel.set()
    with pytest.raises(d.Cancelled):d.export_cube(image,tmp_path,32,lambda *args:None,cancel)


def test_stitch_requires_every_tile_and_crops_to_real_metadata(monkeypatch):
    from streetlevel.dataclasses import Size
    pano=SimpleNamespace(id=PID,image_sizes=[Size(600,300)],tile_size=Size(512,512))
    class Session:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,url):
            from io import BytesIO
            stream=BytesIO();Image.new('RGB',(512,512),(250,0,0) if 'x=0&' in url else (0,0,250)).save(stream,format='PNG')
            return SimpleNamespace(content=stream.getvalue(),raise_for_status=lambda:None)
    monkeypatch.setattr(d,'TimeoutSession',Session)
    progress=[];image,zoom=d.fetch_panorama(pano,4,lambda *args:progress.append(args),threading.Event())
    assert image.size==(600,300);assert zoom==0
    assert image.getpixel((511,299))==(250,0,0);assert image.getpixel((512,299))==(0,0,250)
    assert progress[-1][1:3]==(2,2)


def test_save_result_provenance_no_overwrite_and_cancel_cleanup(tmp_path,monkeypatch):
    pano=SimpleNamespace(id=PID,date='2025-09',lat=35.,lon=139.,heading=12.,pitch=0.,roll=0.)
    monkeypatch.setattr(d,'lookup',lambda *args:pano)
    monkeypatch.setattr(d,'fetch_panorama',lambda *args:(Image.new('RGB',(256,128),(45,85,120)),4))
    options=d.Options(tmp_path,cube=False)
    folder,manifest=d.run(f'https://www.google.com/maps/@?pano={PID}',options)
    other,_=d.run(f'https://www.google.com/maps/@?pano={PID}',options)
    assert folder!=other;assert (folder/'panorama.png').exists();assert manifest['pano_id']==PID
    assert manifest['date']=='2025-09';assert manifest['generative_ai_used'] is False;assert len(manifest['rgb_sha256'])==64
    cancel=threading.Event()
    def cancel_during_save(stage,*args):
        if stage=='save':cancel.set()
    with pytest.raises(d.Cancelled):d.run(f'https://www.google.com/maps/@?pano={PID}',options,cancel_during_save,cancel)
    assert not list(tmp_path.glob('.partial_*'));assert (folder/'panorama.png').exists()
