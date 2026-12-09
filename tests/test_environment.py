"""Validate environment outputs with an independent Radiance reader."""
import json
import threading

import numpy as np
from PIL import Image
import pytest

from downloader import Cancelled
from editor_io import save_export


def decode_hdr(path):
    with path.open('rb') as stream:
        assert stream.readline()==b'#?RADIANCE\n'
        while stream.readline().strip():pass
        minus_y,h,plus_x,w=stream.readline().split();h,w=int(h),int(w)
        assert (minus_y,plus_x)==(b'-Y',b'+X')
        rgbe=np.empty((h,w,4),dtype=np.uint8)
        for y in range(h):
            if 8<=w<=32767:
                assert stream.read(4)==bytes([2,2,w>>8,w&255])
                for c in range(4):
                    x=0
                    while x<w:
                        code=stream.read(1)[0]
                        if code>128:
                            count=code-128;rgbe[y,x:x+count,c]=stream.read(1)[0]
                        else:
                            count=code;assert count>0
                            rgbe[y,x:x+count,c]=np.frombuffer(stream.read(count),np.uint8)
                        x+=count
                    assert x==w
            else:rgbe[y]=np.frombuffer(stream.read(w*4),np.uint8).reshape(w,4)
        assert stream.read()==b''
    power=np.exp2(rgbe[:,:,3].astype(float)-136)
    return np.where(rgbe[:,:,3:]>0,rgbe[:,:,:3]*power[:,:,None],0)


def panorama(width=514,height=257):
    x,y=np.meshgrid(np.arange(width),np.arange(height))
    pixels=np.stack([x%256,y%256,(x+y)%256],axis=2).astype(np.uint8)
    pixels[:height//3]=[255,128,0];pixels[height//3:height//2]=0
    return Image.fromarray(pixels)


def test_environment_png_preserves_every_source_pixel_and_provenance(tmp_path):
    image=panorama()
    original={'pano_id':'exact-id','date':'2025-09','rgb_sha256':'source-hash','local_source':'private-path'}
    folder,info=save_export(image,original,tmp_path,map_type='environment')
    with Image.open(folder/'environment.png') as result:np.testing.assert_array_equal(np.asarray(result),np.asarray(image))
    assert folder.name.startswith('Environment_') and info['width']==514 and info['height']==257
    assert info['horizontal_fov_degrees']==360 and info['vertical_fov_degrees']==180
    assert info['source']['date']=='2025-09' and info['source']['pano_id']=='exact-id'
    assert 'local_source' not in info['source'] and 'local_source' in original
    assert json.loads((folder/'manifest.json').read_text())==info
    assert not (folder/'cubemap').exists() and not (folder/'photo.png').exists()
    other,_=save_export(image,original,tmp_path,map_type='environment')
    assert other!=folder and (folder/'environment.png').exists()


@pytest.mark.parametrize('width',[6,8,254,256,514])
def test_hdr_decodes_linear_rgb_with_correct_orientation_and_run_boundaries(tmp_path,width):
    image=panorama(width,width//2)
    folder,info=save_export(image,{},tmp_path,map_type='environment',map_format='hdr')
    decoded=decode_hdr(folder/'environment.hdr')
    srgb=np.asarray(image).astype(float)/255
    expected=np.where(srgb<=.04045,srgb/12.92,((srgb+.055)/1.055)**2.4)
    np.testing.assert_allclose(decoded,expected,atol=1/256,rtol=0)
    assert info['color_space']=='linear-sRGB'
    assert info['source_dynamic_range']=='LDR' and info['dynamic_range_expanded'] is False
    assert decoded.min()>=0 and decoded.max()<=1


def test_hdr_cancel_removes_only_own_incomplete_export(tmp_path):
    unrelated=tmp_path/'keep.txt';unrelated.write_text('keep')
    cancel=threading.Event()
    def progress(stage,done,total,text):
        if done>0:cancel.set()
    with pytest.raises(Cancelled):save_export(panorama(),{},tmp_path,map_type='environment',map_format='hdr',progress=progress,cancel=cancel)
    assert list(tmp_path.iterdir())==[unrelated]


@pytest.mark.parametrize('kwargs',[{'map_type':'other'},{'map_type':'environment','map_format':'jpeg'}])
def test_invalid_environment_options_leave_no_partial_results(tmp_path,kwargs):
    with pytest.raises(ValueError):save_export(panorama(),{},tmp_path,**kwargs)
    assert not list(tmp_path.iterdir())


def test_environment_rejects_non_2to1_without_distorting_pixels(tmp_path):
    with pytest.raises(ValueError,match='2:1'):save_export(Image.new('RGB',(100,49)),{},tmp_path,map_type='environment')
    assert not list(tmp_path.iterdir())
