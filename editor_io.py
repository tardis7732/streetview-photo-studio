"""Save explicit image/cube exports from an already loaded panorama."""
from datetime import datetime,timezone
from pathlib import Path
import hashlib
import json
import shutil
import threading
import uuid

import numpy as np
from PIL import Image

from downloader import check_cancel,export_cube
from environment_map import export_environment
from projection import render,report


def read_image(path):
    path=Path(path).resolve()
    with Image.open(path) as im:
        if not 1.98<=im.width/im.height<=2.02:raise ValueError('가로:세로가 2:1인 원본 파노라마를 열어 주세요.')
        image=im.convert('RGB')
    manifest={}
    for candidate in [path.parent/'manifest.json',path.with_suffix('.json')]:
        if candidate.is_file():
            try:manifest=json.loads(candidate.read_text(encoding='utf-8-sig'));break
            except (OSError,ValueError):pass
    manifest.update(width=image.width,height=image.height,local_source=str(path))
    if not manifest.get('rgb_sha256'):
        digest=hashlib.sha256()
        for top in range(0,image.height,64):digest.update(image.crop((0,top,image.width,min(image.height,top+64))).tobytes())
        manifest['rgb_sha256']=digest.hexdigest()
    return image,manifest


def save_export(image,source,output,*,frame=None,max_width=3840,cube_size=1280,map_type='cube',map_format='png',progress=lambda *args:None,cancel=None):
    cancel=cancel or threading.Event();check_cancel(cancel)
    if map_type not in {'cube','environment'}:raise ValueError('전체 맵 저장 방식을 다시 선택하세요.')
    root=Path(output).expanduser().resolve();root.mkdir(parents=True,exist_ok=True)
    kind='Photo' if frame else ('Environment' if map_type=='environment' else 'Cubemap')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    target=root/f'{kind}_{stamp}_{uuid.uuid4().hex[:8]}'
    staging=root/('.partial_'+target.name);staging.mkdir()
    try:
        metadata=dict(source);metadata.pop('local_source',None)
        if frame:
            width,height=frame.dimensions(max_width)
            progress('save',0,1,'원본 해상도로 선택 영역 보정 중…')
            photo=render(np.asarray(image),frame,width,height,cancel)
            check_cancel(cancel);photo.save(staging/'photo.png');photo.close()
            metadata=dict(source=metadata,**report(frame,width,height))
            (staging/'photo.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
        elif map_type=='environment':
            result=export_environment(image,staging,map_format,progress,cancel)
            metadata=dict(source=metadata,**result)
            (staging/'manifest.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
        else:
            if cube_size not in {1024,1280,2048}:raise ValueError('큐브 한 면 크기를 다시 선택하세요.')
            folder=staging/'cubemap';folder.mkdir()
            frames=export_cube(image,folder,cube_size,progress,cancel)
            for f in frames:f['pano_id']=source.get('pano_id','local')
            metadata.update(export_type='cube',frames=frames,cube_size=cube_size,cube_fov_degrees=90)
            (staging/'manifest.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
        check_cancel(cancel);staging.rename(target)
        return target,metadata
    except Exception:
        if staging.parent==root and staging.name.startswith('.partial_'):shutil.rmtree(staging)
        raise
