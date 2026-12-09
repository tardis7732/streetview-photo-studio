"""Lossless panorama export and streaming Radiance RGBE from LDR sRGB pixels."""
import numpy as np

from downloader import check_cancel


def _rle(channel):
    """Encode one Radiance channel using runs and literal packets."""
    values=channel.tobytes();length=len(values);out=bytearray();literal=bytearray()
    edges=np.r_[0,np.flatnonzero(channel[1:]!=channel[:-1])+1,length]
    def flush():
        for start in range(0,len(literal),128):
            chunk=literal[start:start+128];out.append(len(chunk));out.extend(chunk)
        literal.clear()
    for begin,end in zip(edges[:-1],edges[1:]):
        count=int(end-begin)
        if count>=4:
            flush()
            while count:
                size=min(count,127);out.extend((128+size,values[begin]));count-=size
        else:
            literal.extend(values[begin:end])
            if len(literal)>=128:flush()
    flush()
    return out


def write_hdr(image,path,progress,cancel):
    """Write scene-linear RGBE; do not infer any uncaptured dynamic range."""
    ramp=np.arange(256,dtype=np.float32)/255
    linear=np.where(ramp<=.04045,ramp/12.92,((ramp+.055)/1.055)**2.4)
    width,height=image.size
    with open(path,'wb') as stream:
        stream.write(f'#?RADIANCE\n# LDR sRGB source converted to linear RGB; no HDR recovery\nFORMAT=32-bit_rle_rgbe\n\n-Y {height} +X {width}\n'.encode('ascii'))
        for top in range(0,height,32):
            check_cancel(cancel)
            pixels=linear[np.asarray(image.crop((0,top,width,min(top+32,height))))]
            maximum=pixels.max(axis=2)
            mantissa,exponent=np.frexp(maximum)
            scale=np.divide(mantissa*256,maximum,out=np.zeros_like(maximum),where=maximum>0)
            rgbe=np.empty((*maximum.shape,4),dtype=np.uint8)
            # Round to the nearest mantissa to avoid a systematic dark bias.
            rgbe[:,:,:3]=np.minimum(np.rint(pixels*scale[:,:,None]),255).astype(np.uint8)
            rgbe[:,:,3]=np.where(maximum>0,exponent+128,0).astype(np.uint8)
            for row in rgbe:
                if 8<=width<=32767:
                    stream.write(bytes((2,2,width>>8,width&255)))
                    for channel in row.T:stream.write(_rle(channel))
                else:stream.write(row.tobytes())
            progress('environment',min(top+32,height),height,'360° HDR 환경맵 저장 중…')


def export_environment(image,folder,file_format,progress,cancel):
    if file_format not in {'png','hdr'}:raise ValueError('환경맵 형식은 PNG 또는 HDR을 선택하세요.')
    if image.width!=image.height*2:raise ValueError('360° 환경맵은 정확히 2:1인 원본 파노라마가 필요합니다.')
    check_cancel(cancel)
    filename='environment.'+file_format
    progress('environment',0,image.height,'360° 환경맵 저장 중…')
    if file_format=='png':image.save(folder/filename)
    else:write_hdr(image,folder/filename,progress,cancel)
    check_cancel(cancel)
    progress('environment',image.height,image.height,'360° 환경맵 저장 완료')
    return dict(export_type='environment',file=filename,format=file_format,width=image.width,height=image.height,
                map_projection='equirectangular',horizontal_fov_degrees=360,vertical_fov_degrees=180,
                color_space='linear-sRGB' if file_format=='hdr' else 'sRGB',source_dynamic_range='LDR',
                dynamic_range_expanded=False,radiometric_calibration='none; relative LDR values',
                orientation='original panorama; selection and viewer rotation not applied')
