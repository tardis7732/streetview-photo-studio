"""Korean/English UI messages and durable, per-user language preferences."""
import json
import os
from pathlib import Path
import re
import string
import tkinter as tk
import uuid
import weakref


LANGUAGES={'한국어':'ko','English':'en'}
EN={
    '설정 / Settings':'Settings / 설정',
    '언어 / Language':'Language / 언어',
    '설정':'Settings',
    '닫기':'Close',
    '지금 화면에 바로 적용됩니다.':'Changes apply immediately.',
    '선택한 언어는 다음 실행에도 유지됩니다.':'Your language is remembered for the next launch.',
    '설정 저장 실패':'Could not save settings',
    '언어는 바뀌었지만 설정 파일을 저장하지 못했습니다.\n{error}':'The language changed, but the preference could not be saved.\n{error}',
    '거리의 한 장면을, 원하는 구도의 사진으로.':'Turn a street scene into your own photograph.',
    '스트리트뷰 링크':'Street View link',
    '원본 품질':'Source quality',
    '빠르게 (3)':'Quick (3)',
    '표준 (4)':'Standard (4)',
    '최대 (5)':'Maximum (5)',
    '링크로 불러오기':'Load from link',
    '01   원본에서 영역 선택':'01   Select from the panorama',
    '드래그로 선택 · 박스 안에서 이동 · 모서리로 크기 조절':'Drag to select · Drag inside to move · Drag corners to resize',
    '다시 선택':'Reset selection',
    '좌우 회전':'Rotate panorama',
    '02   저장될 사진 미리보기':'02   Photo preview',
    '위 파노라마에서 영역을 선택해 주세요.':'Select an area in the panorama above.',
    '파란 박스: 선택 영역   ·   주황 테두리: 실제 저장 범위':'Blue box: selection   ·   Orange outline: exported area',
    '사진으로 저장':'Export photo',
    '선택한 영역만 보정해서 PNG 한 장으로':'Reproject your selection into a single PNG.',
    '화면비 프리셋':'Aspect ratio',
    '1:1 · 정사각형':'1:1 · Square',
    '4:3 · 사진':'4:3 · Photo',
    '3:2 · 사진':'3:2 · Photo',
    '16:9 · 와이드':'16:9 · Wide',
    '2:1 · 와이드':'2:1 · Wide',
    '2.35:1 · 시네마':'2.35:1 · Cinema',
    '2.5:1 · 파노라마 사진':'2.5:1 · Panoramic photo',
    '구도 보정':'Projection',
    '일반 사진 · 직선 유지':'Standard · Rectilinear',
    '넓은 구도 · 늘어짐 완화':'Wide · Panini',
    '가로로 길게 · 원통형':'Extra wide · Cylindrical',
    '최대 너비':'Maximum width',
    '원본 세부 유지':'Keep source detail',
    '선택 영역 사진 저장':'Save selected photo',
    '전체 맵 저장':'Export full map',
    '선택 영역과 별개로 원본 360° 전체 사용':'Use the full 360° source, independently of the crop.',
    '큐브맵 6면':'6-face cubemap',
    '360° 환경맵':'360° map',
    '한 면 크기':'Face size',
    '파일 형식':'File format',
    'PNG · 원본 색상':'PNG · Source colors',
    'HDR · 선형 RGB':'HDR · Linear RGB',
    '정면 · 우 · 후면 · 좌 · 위 · 아래\n90° 정사각형 PNG 6장을 저장해요.':'Front · Right · Back · Left · Up · Down\nExport six square PNGs with a 90° field of view.',
    '2:1 파노라마 한 장 · 원본 해상도 유지\nHDRI처럼 환경 배경으로 사용할 수 있어요.':'One 2:1 panorama at the source resolution.\nUse it as a 360° environment background.',
    '2:1 파노라마 한 장 · 원본 해상도 유지\nHDR 형식이며, 원본의 밝기 정보는 늘어나지 않아요.':'One 2:1 panorama at the source resolution.\nHDR format does not recover extra brightness.',
    '큐브맵 6면 저장':'Save 6-face cubemap',
    '360° 환경맵 저장':'Save 360° environment',
    '저장 위치':'Save location',
    '변경':'Change',
    '저장 폴더 열기':'Open output folder',
    '링크를 불러온 뒤, 원본 위에서 원하는 부분을 선택하세요.':'Load a link, then select an area in the source panorama.',
    '저장 폴더 선택':'Choose an output folder',
    '주소가 필요해요':'Link required',
    '스트리트뷰 링크를 붙여 넣어 주세요.':'Paste a Street View link to continue.',
    '파노라마 이미지를 읽는 중…':'Reading the panorama…',
    '원하는 영역을 드래그해서 선택하세요.':'Drag to select the area you want to save.',
    '선택 {span}° · 보정 사진 화각 {fov}° · {width} × {height}px · {aspect}':'Selected {span}° · Photo FOV {fov}° · {width} × {height}px · {aspect}',
    '보정 미리보기를 만드는 중…':'Rendering the photo preview…',
    '영역을 조정하면 보정 미리보기가 갱신됩니다.':'Adjust the selection to update the photo preview.',
    '저장 폴더':'Output folder',
    '저장 폴더를 선택하세요.':'Choose an output folder.',
    '불러옴 · {date} · {width} × {height}px · 영역을 선택하세요.':'Loaded · {date} · {width} × {height}px · Select an area.',
    '촬영일 미상':'Unknown date',
    '360° 환경맵 저장 완료 · {format} · {width} × {height}px':'360° environment saved · {format} · {width} × {height}px',
    '사진 저장 완료 · {width} × {height}px':'Photo saved · {width} × {height}px',
    '큐브맵 6면 저장 완료':'All six cube faces saved',
    '취소했습니다. 미완성 출력은 정리했습니다.':'Cancelled. Incomplete output has been removed.',
    '작업을 완료하지 못했습니다.':'The operation could not be completed.',
    '작업 실패':'Operation failed',
    '작업을 정리한 뒤 창을 닫습니다…':'Finishing cleanup before closing…',
    '스트리트뷰 링크를 불러오면\n여기에 원본 파노라마가 펼쳐져요.':'Load a Street View link\nto see the source panorama here.',
    '선택 영역이 너무 작습니다. 조금 더 넓게 선택하세요.':'The selection is too small. Select a larger area.',
    '선택 영역이 올바르지 않습니다.':'The selection is invalid.',
    '사진 안에서 영역을 선택하세요.':'Keep the selection inside the panorama.',
    '보정 방식을 선택하세요.':'Choose a projection.',
    '선택한 가로 범위는 {span}°입니다. {limit}° 이하로 줄여 주세요 또는 가로로 길게 옵션을 선택하세요.':'The selected horizontal span is {span}°. Reduce it to {limit}° or less, or choose Extra wide.',
    '선택한 가로 범위는 {span}°입니다. {limit}° 이하로 줄여 주세요.':'The selected horizontal span is {span}°. Reduce it to {limit}° or less.',
    '하늘과 땅을 조금 줄여 세로 범위를 {limit}° 이하로 선택하세요.':'Trim some sky and ground to keep the vertical span within {limit}°.',
    '천정이나 바닥 끝보다 수평선 쪽을 선택하세요.':'Move the selection closer to the horizon, away from the poles.',
    '천정과 바닥 끝을 조금 제외해 주세요.':'Exclude the very top and bottom of the panorama.',
    '화면비는 1:1부터 2.5:1까지 선택하세요.':'Choose an aspect ratio between 1:1 and 2.5:1.',
    '지원하지 않는 출력 크기입니다.':'This output size is not supported.',
    '선택 경계를 벗어납니다. 영역을 수평선 쪽으로 조금 조정해 주세요.':'The photo exceeds the selection. Move the selection closer to the horizon.',
    '360° HDR 환경맵 저장 중…':'Saving the 360° HDR environment…',
    '환경맵 형식은 PNG 또는 HDR을 선택하세요.':'Choose PNG or HDR for the environment map.',
    '360° 환경맵은 정확히 2:1인 원본 파노라마가 필요합니다.':'A 360° environment map requires an exactly 2:1 source panorama.',
    '360° 환경맵 저장 중…':'Saving the 360° environment…',
    '360° 환경맵 저장 완료':'360° environment saved',
    '가로:세로가 2:1인 원본 파노라마를 열어 주세요.':'Open a source panorama with a 2:1 aspect ratio.',
    '전체 맵 저장 방식을 다시 선택하세요.':'Choose a valid full-map export type.',
    '원본 해상도로 선택 영역 보정 중…':'Reprojecting the selected area at source resolution…',
    '큐브 한 면 크기를 다시 선택하세요.':'Choose a valid cube-face size.',
    '취소했습니다.':'Cancelled.',
    '구글 지도 또는 스트리트뷰 링크를 넣어 주세요.':'Enter a Google Maps or Street View link.',
    '스트리트뷰 화면의 전체 주소를 붙여 넣어 주세요.':'Paste the full URL of a Street View panorama.',
    '이 주소에는 촬영 ID가 없습니다. 지도에서 스트리트뷰를 연 뒤 주소를 복사해 주세요.':'This URL has no panorama ID. Open Street View in Maps and copy that URL.',
    '단축 링크를 풀지 못했습니다. 브라우저에서 연 전체 주소를 복사해 주세요.':'The short link could not be resolved. Open it in a browser and copy the full URL.',
    '단축 링크의 이동 횟수가 너무 많습니다. 전체 주소를 사용해 주세요.':'The short link has too many redirects. Use the full URL.',
    '링크의 촬영본을 찾지 못했습니다. 다른 날짜나 근처 촬영본으로 바꾸지 않았습니다.':'The linked panorama could not be found. No other date or nearby panorama was substituted.',
    '요청한 촬영 ID와 응답이 다릅니다. 저장을 중단했습니다.':'The returned panorama ID differs from the requested ID. Export was stopped.',
    '현재 버전은 Google이 촬영한 스트리트뷰 링크를 지원합니다.':'This version supports Google-captured Street View panoramas.',
    '이 촬영본의 원본 크기를 확인하지 못했습니다.':'The dimensions of this panorama could not be determined.',
    '촬영 정보를 받아오지 못했습니다. 인터넷 연결을 확인해 주세요. ({error})':'Could not load panorama metadata. Check your internet connection. ({error})',
    '지원하지 않는 파노라마 크기입니다.':'This panorama size is not supported.',
    '일부 타일의 해상도가 맞지 않습니다.':'Some source tiles have inconsistent dimensions.',
    '타일 {x},{y} 다운로드 실패: {error}':'Failed to download tile {x},{y}: {error}',
    '원본 수집 중 · {done}/{total} 타일':'Downloading source · {done}/{total} tiles',
    '큐브맵 변환 중 · {face}':'Converting cubemap · {face}',
    '원본 품질을 다시 선택하세요.':'Choose a valid source quality.',
    '링크의 촬영 정보를 확인하는 중…':'Checking panorama metadata…',
    '촬영본 확인 · {date} · {pano_id}':'Panorama found · {date} · {pano_id}',
    '해상도 설정을 다시 선택해 주세요.':'Choose valid resolution settings.',
    '저장할 형식을 하나 이상 선택하세요.':'Choose at least one export format.',
    '원본 360° 파노라마 PNG 저장 중…':'Saving the original 360° panorama PNG…',
    '저장 완료 · {date} · {folder}':'Saved · {date} · {folder}',
}


def _patterns():
    for source,target in EN.items():
        pieces=[];fields=[]
        for literal,name,_,_ in string.Formatter().parse(source):
            pieces.append(re.escape(literal))
            if name is not None:pieces.append(f'(?P<{name}>.*?)');fields.append(name)
        if fields:yield re.compile(''.join(pieces),re.DOTALL),target


PATTERNS=tuple(_patterns())


def translate(text,language='ko',_depth=0):
    text=str(text)
    if language!='en':return text
    if text in EN:return EN[text]
    if _depth<5:
        for pattern,target in PATTERNS:
            found=pattern.fullmatch(text)
            if found:return target.format(**{k:translate(v,language,_depth+1) for k,v in found.groupdict().items()})
    return text


def settings_path():
    base=Path(os.environ['LOCALAPPDATA']) if os.environ.get('LOCALAPPDATA') else Path.home()/'.config'
    return base/'StreetViewPhotoStudio'/'settings.json'


def load_language(path=None):
    try:
        data=json.loads(Path(path or settings_path()).read_text(encoding='utf-8'))
        value=data.get('language') if isinstance(data,dict) else None
        return value if value in LANGUAGES.values() else 'ko'
    except (OSError,ValueError):return 'ko'


def save_language(language,path=None):
    if language not in LANGUAGES.values():raise ValueError('Unsupported language')
    path=Path(path or settings_path());path.parent.mkdir(parents=True,exist_ok=True)
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data,dict):data={}
    except (OSError,ValueError):data={}
    data['language']=language
    temporary=path.with_name(f'.settings-{uuid.uuid4().hex}.tmp')
    try:
        temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


class Localizer:
    def __init__(self,language):
        self.language=language;self.widgets=weakref.WeakKeyDictionary();self.listeners=[]

    def text(self,text):return translate(text,self.language)

    def set_text(self,widget,text):
        self.widgets[widget]=text;widget.configure(text=self.text(text));return widget

    def set_language(self,language):
        if language not in LANGUAGES.values():raise ValueError('Unsupported language')
        self.language=language
        for widget,text in list(self.widgets.items()):
            if widget.winfo_exists():widget.configure(text=self.text(text))
            else:del self.widgets[widget]
        for callback in self.listeners:callback()


class LocalizedVar(tk.StringVar):
    def __init__(self,locale,value=''):
        self.locale=locale;self.original=value
        super().__init__(value=locale.text(value));locale.listeners.append(self.refresh_language)

    def set(self,value):
        self.original=str(value);super().set(self.locale.text(self.original))

    def refresh_language(self):super().set(self.locale.text(self.original))
