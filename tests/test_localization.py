import ast
import json
from pathlib import Path
import re
import string

import pytest

from localization import EN,Localizer,load_language,save_language,translate


def test_preferences_round_trip_preserve_other_settings_and_do_not_leave_partial_files(tmp_path):
    path=tmp_path/'profile'/'settings.json'
    assert load_language(path)=='ko'
    save_language('en',path);assert load_language(path)=='en'
    data=json.loads(path.read_text());data['other']={'value':7};path.write_text(json.dumps(data))
    save_language('ko',path);assert load_language(path)=='ko'
    assert json.loads(path.read_text())['other']=={'value':7}
    assert list(path.parent.iterdir())==[path]
    with pytest.raises(ValueError):save_language('de',path)
    assert load_language(path)=='ko'


@pytest.mark.parametrize('content',['not json','[]','null','{"language":"xx"}','{"language":["en"]}'])
def test_invalid_settings_fall_back_without_crashing(tmp_path,content):
    path=tmp_path/'settings.json';path.write_text(content)
    assert load_language(path)=='ko'


def test_settings_replace_failure_keeps_previous_preference_and_cleans_own_temporary_file(tmp_path,monkeypatch):
    path=tmp_path/'settings.json';save_language('ko',path)
    def denied(*args):raise PermissionError('read only')
    monkeypatch.setattr('localization.os.replace',denied)
    with pytest.raises(PermissionError):save_language('en',path)
    assert load_language(path)=='ko' and list(tmp_path.iterdir())==[path]


def test_all_templates_format_and_translate_nested_values_without_korean_leaks():
    for source in EN:
        fields=[name for _,name,_,_ in string.Formatter().parse(source) if name is not None]
        example=source.format(**{key:'촬영일 미상' if key=='date' else '16:9 · 와이드' if key=='aspect' else '123' for key in fields})
        if source not in {'설정 / Settings','언어 / Language'}:
            assert not re.search('[가-힣]',translate(example,'en')),(source,translate(example,'en'))
        assert translate(example,'ko')==example
    assert translate('HTTP 503: try again','en')=='HTTP 503: try again'
    assert translate('타일 3,4 다운로드 실패: 선택 영역이 올바르지 않습니다.','en')=='Failed to download tile 3,4: The selection is invalid.'


def test_static_ui_labels_and_backend_errors_are_in_the_catalog():
    root=Path(__file__).resolve().parents[1]
    for name in ['app.py','selection_canvas.py','editor_io.py','environment_map.py','projection.py','downloader.py']:
        tree=ast.parse((root/name).read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call):continue
            func=node.func.attr if isinstance(node.func,ast.Attribute) else getattr(node.func,'id','')
            if func in {'label','button'}:
                values=node.args[1:2]
            elif func in {'ValueError','RuntimeError'}:
                values=node.args[:1]
            else:continue
            for value in values:
                if isinstance(value,ast.Constant) and isinstance(value.value,str) and re.search('[가-힣]',value.value):
                    assert value.value in EN,(name,value.value)


def test_live_label_changes_and_prunes_closed_dialogs():
    class Label:
        def __init__(self):self.exists=True;self.value=None
        def winfo_exists(self):return self.exists
        def configure(self,**kwargs):self.value=kwargs['text']
    locale=Localizer('ko');active=Label();closed=Label()
    locale.set_text(active,'저장 위치');locale.set_text(closed,'닫기');closed.exists=False
    locale.set_language('en');assert active.value=='Save location' and closed not in locale.widgets
    locale.set_language('ko');assert active.value=='저장 위치'
