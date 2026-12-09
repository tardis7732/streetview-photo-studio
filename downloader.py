"""Exact-link Street View collection and source-pixel cubemap export."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
import hashlib
import json
import math
import re
import shutil
import threading
import uuid

import numpy as np
from PIL import Image
import requests


VERSION = '3.1.0'
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0.0.0 Safari/537.36',
           'Referer': 'https://www.google.com/maps/', 'Accept-Language': 'ko-KR,ko;q=0.9,en;q=0.8'}
ROTATIONS = {
    'front': [[1,0,0],[0,1,0],[0,0,1]],
    'right': [[0,0,1],[0,1,0],[-1,0,0]],
    'back': [[-1,0,0],[0,1,0],[0,0,-1]],
    'left': [[0,0,-1],[0,1,0],[1,0,0]],
    'up': [[1,0,0],[0,0,-1],[0,1,0]],
    'down': [[1,0,0],[0,0,1],[0,-1,0]],
}


class Cancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel.is_set():
        raise Cancelled('취소했습니다.')


class TimeoutSession(requests.Session):
    def __init__(self):
        super().__init__()
        self.headers.update(HEADERS)

    def request(self, *args, **kwargs):
        kwargs.setdefault('timeout', (10, 35))
        return super().request(*args, **kwargs)


def google_url(url):
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    countries = {'com','co.kr','co.jp','co.uk','de','fr','es','it','ca','com.au','co.in','com.br','nl','co.nz','ch','at','be','ie'}
    allowed = host in {'maps.app.goo.gl', 'goo.gl'} or any(host in {f'google.{c}', f'www.google.{c}', f'maps.google.{c}'} for c in countries)
    if parts.scheme not in {'https','http'} or not allowed or parts.username or parts.password or parts.port not in {None,80,443}:
        raise ValueError('구글 지도 또는 스트리트뷰 링크를 넣어 주세요.')
    return parts


@dataclass(frozen=True)
class Link:
    original: str
    resolved: str
    pano_id: str


def parse_link(text, session=None, cancel=None):
    """Accept Maps URLs, including short URLs, but never search for nearby imagery."""
    match = re.search(r'https?://[^\s<>"\]]+', text.strip())
    if not match:
        raise ValueError('스트리트뷰 화면의 전체 주소를 붙여 넣어 주세요.')
    url = match.group().rstrip(')')
    original = url
    owned = session is None
    session = session or TimeoutSession()
    try:
        for _ in range(7):
            if cancel:check_cancel(cancel)
            parts = google_url(url)
            decoded = unquote(unquote(url))
            query = parse_qs(parts.query)
            pano = (query.get('pano') or query.get('panoid') or [None])[0]
            if not pano:
                found = re.search(r'!1s([A-Za-z0-9_-]{10,256})!2e', decoded)
                if not found:
                    found = re.search(r'(?:[?&])panoid=([A-Za-z0-9_-]{10,256})(?:&|!|$)', decoded)
                pano = found.group(1) if found else None
            if pano and re.fullmatch(r'[A-Za-z0-9_-]{10,256}', pano):
                return Link(original, url, pano)
            if parts.hostname not in {'maps.app.goo.gl','goo.gl'}:
                raise ValueError('이 주소에는 촬영 ID가 없습니다. 지도에서 스트리트뷰를 연 뒤 주소를 복사해 주세요.')
            response = session.get(url, allow_redirects=False)
            response.raise_for_status()
            if response.status_code not in {301,302,303,307,308} or not response.headers.get('Location'):
                raise ValueError('단축 링크를 풀지 못했습니다. 브라우저에서 연 전체 주소를 복사해 주세요.')
            url = urljoin(url, response.headers['Location'])
        raise ValueError('단축 링크의 이동 횟수가 너무 많습니다. 전체 주소를 사용해 주세요.')
    finally:
        if owned:session.close()


def lookup(pano_id, cancel):
    from streetlevel import streetview
    error = None
    for attempt in range(3):
        check_cancel(cancel)
        try:
            with TimeoutSession() as session:
                pano = streetview.find_panorama_by_id(pano_id, locale='ko-KR', session=session)
            if pano is None:
                raise ValueError('링크의 촬영본을 찾지 못했습니다. 다른 날짜나 근처 촬영본으로 바꾸지 않았습니다.')
            if pano.id != pano_id:
                raise ValueError('요청한 촬영 ID와 응답이 다릅니다. 저장을 중단했습니다.')
            if pano.is_third_party:
                raise ValueError('현재 버전은 Google이 촬영한 스트리트뷰 링크를 지원합니다.')
            if not pano.image_sizes or not pano.tile_size:
                raise ValueError('이 촬영본의 원본 크기를 확인하지 못했습니다.')
            return pano
        except (requests.RequestException, IndexError, KeyError, json.JSONDecodeError) as exc:
            error = exc
            if attempt < 2 and cancel.wait(1 + attempt):check_cancel(cancel)
    raise RuntimeError(f'촬영 정보를 받아오지 못했습니다. 인터넷 연결을 확인해 주세요. ({error})')


def fetch_panorama(pano, zoom, progress, cancel):
    # Private URL builder is pinned to streetlevel 0.13.0; its metadata supplies
    # actual image/tile dimensions rather than guessing a black border crop.
    from streetlevel.streetview.streetview import _generate_tile_list
    zoom = min(zoom, len(pano.image_sizes)-1)
    size, tile_size = pano.image_sizes[zoom], pano.tile_size
    if size.x < 32 or size.y < 16 or size.x*size.y > 160_000_000:
        raise ValueError('지원하지 않는 파노라마 크기입니다.')
    tiles = _generate_tile_list(pano, zoom)
    image = Image.new('RGB', (size.x, size.y))

    def fetch(tile):
        last = None
        with TimeoutSession() as session:
            for attempt in range(3):
                check_cancel(cancel)
                try:
                    response = session.get(tile.url)
                    response.raise_for_status()
                    with Image.open(BytesIO(response.content)) as im:
                        rgb = im.convert('RGB')
                    required_w = min(tile_size.x, size.x-tile.x*tile_size.x)
                    required_h = min(tile_size.y, size.y-tile.y*tile_size.y)
                    if rgb.width < required_w or rgb.height < required_h:
                        raise ValueError('일부 타일의 해상도가 맞지 않습니다.')
                    return tile, rgb
                except (requests.RequestException, OSError, ValueError) as exc:
                    last = exc
                    if attempt < 2 and cancel.wait(1 + attempt):check_cancel(cancel)
            raise RuntimeError(f'타일 {tile.x},{tile.y} 다운로드 실패: {last}')

    executor = ThreadPoolExecutor(max_workers=4)
    pending = [executor.submit(fetch, tile) for tile in tiles]
    try:
        for done, future in enumerate(as_completed(pending), 1):
            check_cancel(cancel)
            tile, rgb = future.result()
            image.paste(rgb, (tile.x*tile_size.x, tile.y*tile_size.y))
            rgb.close()
            progress('download', done, len(tiles), f'원본 수집 중 · {done}/{len(tiles)} 타일')
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
    check_cancel(cancel)
    return image, zoom


def export_cube(image, folder, size, progress, cancel):
    """90-degree cube, pixel-center rays, wrap-safe linear RGB bilinear sampling."""
    pixels = np.asarray(image.convert('RGB'))
    h, w = pixels.shape[:2]
    lut = np.arange(256, dtype=np.float32)/255
    lut = np.where(lut <= .04045, lut/12.92, ((lut+.055)/1.055)**2.4)
    frames = []
    for index, (face, rotation) in enumerate(ROTATIONS.items()):
        progress('cube', index, 6, f'큐브맵 변환 중 · {face}')
        result = np.empty((size, size, 3), np.uint8)
        R = np.asarray(rotation, dtype=np.float64)
        for start in range(0, size, 64):
            check_cancel(cancel)
            stop = min(size, start+64)
            x, y = np.meshgrid((np.arange(size)+.5-size/2)/(size/2), (np.arange(start,stop)+.5-size/2)/(size/2))
            rays = np.stack([x,y,np.ones_like(x)],-1) @ R.T
            u = (np.arctan2(rays[...,0],rays[...,2])/(2*np.pi)+.5)*w-.5
            v = np.clip((np.arctan2(rays[...,1],np.hypot(rays[...,0],rays[...,2]))/np.pi+.5)*h-.5,0,h-1)
            x0, y0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
            dx, dy = (u-x0)[...,None], (v-y0)[...,None]
            x1, y1 = (x0+1)%w, np.minimum(y0+1,h-1)
            x0 %= w
            linear = (lut[pixels[y0,x0]]*(1-dx)+lut[pixels[y0,x1]]*dx)*(1-dy)+(lut[pixels[y1,x0]]*(1-dx)+lut[pixels[y1,x1]]*dx)*dy
            srgb = np.where(linear <= .0031308, linear*12.92, 1.055*linear**(1/2.4)-.055)
            result[start:stop] = np.rint(np.clip(srgb,0,1)*255).astype(np.uint8)
        Image.fromarray(result).save(folder/(face+'.png'))
        T = np.eye(4);T[:3,:3] = R
        frames.append(dict(face=face,file_path='cubemap/'+face+'.png',w=size,h=size,fl_x=size/2,fl_y=size/2,cx=size/2,cy=size/2,camera_to_station_cv=T.tolist()))
    progress('cube',6,6,'큐브맵 6면 저장 완료')
    return frames


@dataclass(frozen=True)
class Options:
    output: Path
    zoom: int = 4
    cube_size: int = 1280
    panorama: bool = True
    cube: bool = True


def load_source(link_text,zoom=4,progress=lambda *args:None,cancel=None):
    cancel=cancel or threading.Event()
    if zoom not in {3,4,5}:raise ValueError('원본 품질을 다시 선택하세요.')
    progress('metadata',0,0,'링크의 촬영 정보를 확인하는 중…')
    link=parse_link(link_text,cancel=cancel);pano=lookup(link.pano_id,cancel)
    progress('metadata',0,0,f'촬영본 확인 · {pano.date or "촬영일 미상"} · {pano.id}')
    image,actual_zoom=fetch_panorama(pano,zoom,progress,cancel)
    digest=hashlib.sha256()
    try:
        for top in range(0,image.height,64):
            check_cancel(cancel);digest.update(image.crop((0,top,image.width,min(image.height,top+64))).tobytes())
    except Exception:
        image.close();raise
    manifest=dict(application='Street View Link Downloader',version=VERSION,source_url=link.original,resolved_url=link.resolved,
                  pano_id=pano.id,date=str(pano.date) if pano.date else None,lat=pano.lat,lon=pano.lon,
                  heading_degrees=pano.heading,pitch_degrees=pano.pitch,roll_degrees=pano.roll,
                  width=image.width,height=image.height,requested_zoom=zoom,actual_zoom=actual_zoom,
                  copyright=getattr(pano,'copyright_message',None),generative_ai_used=False,inpainting_used=False,
                  coordinate_frame='source panorama CV: +X right, +Y down, +Z forward',rgb_sha256=digest.hexdigest())
    return image,manifest


def run(link_text, options, progress=lambda *args: None, cancel=None):
    cancel = cancel or threading.Event()
    if options.zoom not in {3,4,5} or options.cube_size not in {1024,1280,2048}:
        raise ValueError('해상도 설정을 다시 선택해 주세요.')
    if not (options.panorama or options.cube):raise ValueError('저장할 형식을 하나 이상 선택하세요.')
    image,manifest=load_source(link_text,options.zoom,progress,cancel)
    date=manifest['date'] or '촬영일 미상';pano_id=manifest['pano_id']
    output = Path(options.output).expanduser().resolve()
    output.mkdir(parents=True,exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    stem = 'StreetView_'+(manifest['date'] or 'unknown')+'_'+pano_id[:22]+'_'+stamp+'_'+uuid.uuid4().hex[:6]
    staging = output/('.partial_'+stem)
    staging.mkdir()
    try:
        if options.panorama:
            check_cancel(cancel);progress('save',0,1,'원본 360° 파노라마 PNG 저장 중…')
            image.save(staging/'panorama.png')
            manifest['panorama_file']='panorama.png'
        if options.cube:
            cube = staging/'cubemap';cube.mkdir()
            frames = export_cube(image,cube,options.cube_size,progress,cancel)
            for frame in frames:frame['pano_id']=pano_id
            manifest.update(frames=frames,cube_size=options.cube_size,cube_fov_degrees=90)
        check_cancel(cancel)
        (staging/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        (staging/'원본 링크.url').write_text('[InternetShortcut]\nURL='+manifest['resolved_url']+'\n',encoding='utf-8')
        target = output/stem
        staging.rename(target)
        progress('done',1,1,f'저장 완료 · {date} · {target}')
        return target, manifest
    except Exception:
        if staging.parent == output and staging.name.startswith('.partial_'):
            shutil.rmtree(staging)
        raise
    finally:
        image.close()
