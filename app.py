"""Load a panorama, select a box, preview a photograph, then explicitly export."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog,messagebox,ttk
import customtkinter as ctk

import numpy as np
from PIL import Image,ImageTk

from downloader import Cancelled,load_source,VERSION
from editor_io import read_image,save_export
from projection import footprint,make_frame,render
from selection_canvas import SelectionCanvas
from localization import LANGUAGES,Localizer,LocalizedVar,load_language,save_language
import ui_theme as ui


ASPECTS={'1:1 · 정사각형':1.,'4:3 · 사진':4/3,'3:2 · 사진':1.5,'16:9 · 와이드':16/9,'2:1 · 와이드':2.,'2.35:1 · 시네마':2.35,'2.5:1 · 파노라마 사진':2.5}
PROJECTIONS={'일반 사진 · 직선 유지':'rectilinear','넓은 구도 · 늘어짐 완화':'panini','가로로 길게 · 원통형':'cylindrical'}


class App:
    def __init__(self,root,initial_url='',output=None,initial_image=None):
        self.root=root;self.locale=Localizer(load_language());self.settings_window=None;self.busy=False;self.events=queue.Queue();self.cancel=threading.Event();self.last_folder=None;self.close_when_idle=False
        self.image=None;self.source={};self.preview_pixels=None;self.frame=None;self.preview_photo=None
        self.preview_generation=0;self.preview_cancel=threading.Event();self.preview_timer=None;self.preview_ready=False
        self.pool=ThreadPoolExecutor(max_workers=1);self.preview_future=None
        root.title('Street View Photo Studio');root.configure(fg_color=ui.BG);root.protocol('WM_DELETE_WINDOW',self.close)
        scale=root._get_window_scaling()
        width=min(1440,max(1000,int(root.winfo_screenwidth()/scale)-60))
        height=min(1080,max(620,int(root.winfo_screenheight()/scale)-100))
        root.geometry(f'{width}x{height}');root.minsize(1000,620)
        outer=ctk.CTkFrame(root,fg_color='transparent');outer.pack(fill='both',expand=True,padx=24,pady=20)
        outer.columnconfigure(0,weight=1);outer.rowconfigure(2,weight=1)
        header=ctk.CTkFrame(outer,fg_color='transparent');header.grid(row=0,column=0,sticky='ew',pady=(0,16));header.columnconfigure(1,weight=1)
        ctk.CTkLabel(header,text='SV',width=44,height=44,corner_radius=13,fg_color=ui.PRIMARY,text_color='white',font=ui.font(18,True)).grid(row=0,column=0,rowspan=2,padx=(0,12))
        self.label(header,'Street View Photo Studio',size=21,bold=True).grid(row=0,column=1,sticky='w')
        self.label(header,'거리의 한 장면을, 원하는 구도의 사진으로.',muted=True).grid(row=1,column=1,sticky='w')
        ctk.CTkLabel(header,text=f'v{VERSION}',font=ui.font(12),text_color=ui.PRIMARY,fg_color=ui.TINT,corner_radius=8,width=68,height=28).grid(row=0,column=2,rowspan=2)
        self.settings_button=self.button(header,'설정 / Settings',self.open_settings,width=132)
        self.settings_button.grid(row=0,column=3,rowspan=2,padx=(12,0))
        links=ctk.CTkFrame(outer,fg_color=ui.SURFACE,corner_radius=16);links.grid(row=1,column=0,sticky='ew',pady=(0,16));links.columnconfigure(0,weight=1)
        self.label(links,'스트리트뷰 링크',bold=True).grid(row=0,column=0,sticky='w',padx=16,pady=(12,4))
        self.label(links,'원본 품질',muted=True).grid(row=0,column=1,sticky='w',padx=8,pady=(12,4))
        self.url=tk.StringVar(value=initial_url)
        self.entry=ctk.CTkEntry(links,textvariable=self.url,height=42,corner_radius=10,font=ui.font(),fg_color=ui.BG,border_color=ui.LINE,border_width=1,text_color=ui.TEXT)
        self.entry.grid(row=1,column=0,sticky='ew',padx=(16,8),pady=(0,16));self.entry.bind('<Return>',lambda event:self.load_link())
        self.quality=self.combo(links,['빠르게 (3)','표준 (4)','최대 (5)'],'표준 (4)',width=144)
        self.quality.grid(row=1,column=1,padx=8,pady=(0,16))
        self.load_button=self.button(links,'링크로 불러오기',self.load_link,width=150);self.load_button.grid(row=1,column=2,padx=(8,16),pady=(0,16))
        body=ctk.CTkFrame(outer,fg_color='transparent');body.grid(row=2,column=0,sticky='nsew');body.columnconfigure(0,weight=1);body.rowconfigure(0,weight=1)
        workspace=ctk.CTkFrame(body,fg_color='transparent');workspace.grid(row=0,column=0,sticky='nsew',padx=(0,16));workspace.columnconfigure(0,weight=1);workspace.rowconfigure(0,weight=3);workspace.rowconfigure(1,weight=2)
        overview=ctk.CTkFrame(workspace,fg_color=ui.SURFACE,corner_radius=16);overview.grid(row=0,column=0,sticky='nsew',pady=(0,12));overview.columnconfigure(0,weight=1);overview.rowconfigure(2,weight=1)
        self.label(overview,'01   원본에서 영역 선택',size=15,bold=True).grid(row=0,column=0,sticky='w',padx=16,pady=(12,4))
        self.label(overview,'드래그로 선택 · 박스 안에서 이동 · 모서리로 크기 조절',size=12,muted=True).grid(row=1,column=0,sticky='w',padx=16,pady=(0,4))
        self.reset_button=self.button(overview,'다시 선택',lambda:self.canvas.reset(),width=88);self.reset_button.grid(row=0,column=1,rowspan=2,padx=16,pady=8)
        self.canvas=SelectionCanvas(overview,self.selection_changed,self.locale.text);self.canvas.grid(row=2,column=0,columnspan=2,sticky='nsew',padx=12,pady=4)
        options=ctk.CTkFrame(overview,fg_color='transparent');options.grid(row=3,column=0,columnspan=2,sticky='ew',padx=16,pady=(4,12));options.columnconfigure(1,weight=1)
        self.label(options,'좌우 회전',size=12,muted=True).grid(row=0,column=0,padx=(0,12))
        self.rotation=ctk.CTkSlider(options,from_=0,to=360,command=self.rotate,progress_color=ui.PRIMARY,button_color=ui.PRIMARY,button_hover_color=ui.PRIMARY_HOVER,fg_color=ui.LINE,height=18)
        self.rotation.set(0);self.rotation.grid(row=0,column=1,sticky='ew')
        self.rotation_label=self.label(options,'0°',size=12,muted=True,width=42);self.rotation_label.grid(row=0,column=2,padx=(12,0))
        preview_card=ctk.CTkFrame(workspace,fg_color=ui.SURFACE,corner_radius=16);preview_card.grid(row=1,column=0,sticky='nsew');preview_card.columnconfigure(0,weight=1);preview_card.rowconfigure(1,weight=1)
        self.label(preview_card,'02   저장될 사진 미리보기',size=15,bold=True).grid(row=0,column=0,sticky='w',padx=16,pady=(12,6))
        self.preview=tk.Canvas(preview_card,bg=ui.VIEW,width=1,height=1,highlightthickness=0);self.preview.grid(row=1,column=0,sticky='nsew',padx=12,pady=(0,6))
        self.preview.bind('<Configure>',lambda event:self.draw_preview())
        self.preview_image=None;self.preview_text='위 파노라마에서 영역을 선택해 주세요.'
        self.selection_info=LocalizedVar(self.locale,value='파란 박스: 선택 영역   ·   주황 테두리: 실제 저장 범위')
        self.label(preview_card,textvariable=self.selection_info,size=12,muted=True,wraplength=700).grid(row=2,column=0,sticky='w',padx=16,pady=(0,12))
        sidebar=ctk.CTkScrollableFrame(body,width=310,fg_color='transparent',corner_radius=0,scrollbar_button_color=ui.LINE,scrollbar_button_hover_color='#AFBAC8')
        sidebar.grid(row=0,column=1,sticky='ns');sidebar.columnconfigure(0,weight=1)
        tools=ctk.CTkFrame(sidebar,fg_color=ui.SURFACE,corner_radius=16);tools.grid(row=0,column=0,sticky='ew',pady=(0,12));tools.columnconfigure(0,weight=1)
        self.label(tools,'사진으로 저장',size=17,bold=True).grid(row=0,column=0,sticky='w',padx=20,pady=(14,2))
        self.label(tools,'선택한 영역만 보정해서 PNG 한 장으로',size=12,muted=True,wraplength=268,justify='left').grid(row=1,column=0,sticky='w',padx=20,pady=(0,12))
        self.label(tools,'화면비 프리셋',size=12,bold=True).grid(row=2,column=0,sticky='w',padx=20,pady=(0,4))
        self.aspect=self.combo(tools,list(ASPECTS),'16:9 · 와이드',self.change_aspect,width=268);self.aspect.grid(row=3,column=0,sticky='ew',padx=20,pady=(0,12))
        self.label(tools,'구도 보정',size=12,bold=True).grid(row=4,column=0,sticky='w',padx=20,pady=(0,4))
        self.projection=self.combo(tools,list(PROJECTIONS),'일반 사진 · 직선 유지',lambda value:self.selection_changed());self.projection.grid(row=5,column=0,sticky='ew',padx=20,pady=(0,12))
        self.label(tools,'최대 너비',size=12,bold=True).grid(row=6,column=0,sticky='w',padx=20,pady=(0,4))
        self.width=self.combo(tools,['1920px','3840px','원본 세부 유지'],'3840px',lambda value:self.selection_changed());self.width.grid(row=7,column=0,sticky='ew',padx=20,pady=(0,12))
        self.save_photo=self.button(tools,'선택 영역 사진 저장',self.save_clip,primary=True,state='disabled');self.save_photo.grid(row=8,column=0,sticky='ew',padx=20,pady=(0,20))
        maps=ctk.CTkFrame(sidebar,fg_color=ui.SURFACE,corner_radius=16);maps.grid(row=1,column=0,sticky='ew');maps.columnconfigure(0,weight=1)
        self.label(maps,'전체 맵 저장',size=17,bold=True).grid(row=0,column=0,sticky='w',padx=20,pady=(18,2))
        self.label(maps,'선택 영역과 별개로 원본 360° 전체 사용',size=12,muted=True,wraplength=268,justify='left').grid(row=1,column=0,sticky='w',padx=20,pady=(0,12))
        self.map_type=ui.MapChoice(maps,self.change_map_type,self.locale)
        self.map_type.set('큐브맵 6면');self.map_type.grid(row=2,column=0,sticky='ew',padx=20,pady=(0,12))
        self.map_settings=ctk.CTkFrame(maps,fg_color='transparent');self.map_settings.grid(row=3,column=0,sticky='ew',padx=20);self.map_settings.columnconfigure(1,weight=1)
        self.map_setting_label=self.label(self.map_settings,'한 면 크기',size=12,bold=True);self.map_setting_label.grid(row=0,column=0,padx=(0,12))
        self.cube_size=self.combo(self.map_settings,['1024px','1280px','2048px'],'1280px',width=152);self.cube_size.grid(row=0,column=1,sticky='ew')
        self.map_format=self.combo(self.map_settings,['PNG · 원본 색상','HDR · 선형 RGB'],'PNG · 원본 색상',lambda value:self.change_map_type(),width=152)
        self.map_help=self.label(maps,'정면 · 우 · 후면 · 좌 · 위 · 아래\n90° 정사각형 PNG 6장을 저장해요.',size=12,muted=True,justify='left',wraplength=268,height=50)
        self.map_help.grid(row=4,column=0,sticky='w',padx=20,pady=(8,12))
        self.save_cube=self.button(maps,'큐브맵 6면 저장',self.save_cubemap,state='disabled');self.save_cube.grid(row=5,column=0,sticky='ew',padx=20,pady=(0,20))
        paths=ctk.CTkFrame(outer,fg_color=ui.SURFACE,corner_radius=12);paths.grid(row=3,column=0,sticky='ew',pady=(16,10));paths.columnconfigure(1,weight=1)
        self.label(paths,'저장 위치',size=12,bold=True).grid(row=0,column=0,padx=16,pady=12)
        self.output=tk.StringVar(value=str(output or Path.home()/'Downloads'/'StreetView'))
        self.output_entry=ctk.CTkEntry(paths,textvariable=self.output,height=38,font=ui.font(12),fg_color=ui.BG,border_width=0,text_color=ui.MUTED);self.output_entry.grid(row=0,column=1,sticky='ew')
        self.browse=self.button(paths,'변경',self.choose_folder,width=64);self.browse.grid(row=0,column=2,padx=8)
        self.open_folder_button=self.button(paths,'저장 폴더 열기',self.open_folder,width=130,state='disabled');self.open_folder_button.grid(row=0,column=3,padx=(0,12))
        self.status=LocalizedVar(self.locale,value='링크를 불러온 뒤, 원본 위에서 원하는 부분을 선택하세요.')
        self.label(outer,textvariable=self.status,size=12,muted=True).grid(row=4,column=0,sticky='w',pady=(0,6))
        style=ttk.Style();style.theme_use('clam');style.configure('Studio.Horizontal.TProgressbar',troughcolor=ui.BG,background=ui.PRIMARY,borderwidth=0,lightcolor=ui.PRIMARY,darkcolor=ui.PRIMARY)
        self.bar=ttk.Progressbar(outer,maximum=100,style='Studio.Horizontal.TProgressbar',length=4);self.bar.grid(row=5,column=0,sticky='ew')
        root.after(100,self.poll)
        if initial_image:root.after(200,lambda:self.load_local(initial_image))

    def label(self,parent,text='',**kwargs):
        widget=ui.label(parent,text,**kwargs)
        return widget if 'textvariable' in kwargs else self.locale.set_text(widget,text)

    def button(self,parent,text,command,**kwargs):
        return self.locale.set_text(ui.button(parent,text,command,**kwargs),text)

    def combo(self,parent,values,value,command=None,**kwargs):
        return ui.combo(parent,values,value,command,locale=self.locale,**kwargs)

    def open_settings(self):
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift();self.settings_window.focus_force();return
        dialog=ctk.CTkToplevel(self.root);self.settings_window=dialog
        dialog.title(self.locale.text('설정 / Settings'));dialog.geometry('440x280');dialog.resizable(False,False)
        dialog.configure(fg_color=ui.BG);dialog.transient(self.root)
        content=ctk.CTkFrame(dialog,fg_color=ui.SURFACE,corner_radius=16);content.pack(fill='both',expand=True,padx=20,pady=20)
        self.label(content,'언어 / Language',size=18,bold=True).pack(anchor='w',padx=20,pady=(16,4))
        self.label(content,'지금 화면에 바로 적용됩니다.',muted=True).pack(anchor='w',padx=20,pady=(0,12))
        self.language_option=ui.combo(content,list(LANGUAGES),next(k for k,v in LANGUAGES.items() if v==self.locale.language),self.change_language,width=320)
        self.language_option.pack(fill='x',padx=20,pady=(0,12))
        self.label(content,'선택한 언어는 다음 실행에도 유지됩니다.',size=12,muted=True,wraplength=360).pack(anchor='w',padx=20)
        self.button(content,'닫기',dialog.destroy,width=100).pack(anchor='e',padx=20,pady=16)
        dialog.after(100,dialog.lift)

    def change_language(self,selection):
        language=LANGUAGES[selection]
        self.locale.set_language(language)
        self.canvas.redraw();self.draw_preview()
        if self.settings_window and self.settings_window.winfo_exists():self.settings_window.title(self.locale.text('설정 / Settings'))
        try:save_language(language)
        except OSError as error:
            messagebox.showwarning(self.locale.text('설정 저장 실패'),self.locale.text('언어는 바뀌었지만 설정 파일을 저장하지 못했습니다.\n{error}'.format(error=error)),parent=self.root)

    def choose_folder(self):
        selected=filedialog.askdirectory(parent=self.root,title=self.locale.text('저장 폴더 선택'))
        if selected:self.output.set(selected)

    def open_folder(self):
        if self.last_folder and self.last_folder.is_dir():os.startfile(self.last_folder)

    def set_busy(self,busy):
        self.busy=busy;self.canvas.enabled=not busy
        for widget in [self.entry,self.load_button,self.browse,self.output_entry,self.rotation,self.reset_button]:widget.configure(state='disabled' if busy else 'normal')
        for widget in [self.aspect,self.projection,self.width,self.quality,self.cube_size,self.map_format]:widget.configure(state='disabled' if busy else 'readonly')
        self.map_type.configure(state='disabled' if busy else 'normal')
        self.save_photo.configure(state='normal' if self.frame and self.preview_ready and not busy else 'disabled')
        self.save_cube.configure(state='normal' if self.image and not busy else 'disabled')
        self.open_folder_button.configure(state='normal' if self.last_folder and not busy else 'disabled')

    def start_worker(self,job):
        if self.busy:return
        self.cancel=threading.Event();self.set_busy(True);self.bar['value']=0
        def worker():
            try:self.events.put(job())
            except Cancelled:self.events.put(('cancelled',None))
            except Exception as error:self.events.put(('error',str(error)))
        threading.Thread(target=worker,daemon=True).start()

    def progress(self,*event):self.events.put(('progress',event))

    def load_link(self):
        url=self.url.get().strip()
        if not url:messagebox.showinfo(self.locale.text('주소가 필요해요'),self.locale.text('스트리트뷰 링크를 붙여 넣어 주세요.'),parent=self.root);return
        zoom=int(self.quality.get()[-2])
        self.start_worker(lambda:('loaded',load_source(url,zoom,self.progress,self.cancel)))

    def load_local(self,path):
        self.status.set('파노라마 이미지를 읽는 중…');self.start_worker(lambda:('loaded',read_image(path)))

    def rotate(self,value):
        self.locale.set_text(self.rotation_label,f'{float(value):.0f}°')
        if hasattr(self,'canvas'):self.canvas.set_offset(float(value)/360)

    def change_aspect(self,event=None):self.canvas.set_aspect(ASPECTS[self.aspect.get()])

    def change_map_type(self,value=None):
        environment=self.map_type.get()=='360° 환경맵'
        self.cube_size.grid_remove();self.map_format.grid_remove()
        if environment:
            self.map_format.grid(row=0,column=1,sticky='ew');self.locale.set_text(self.map_setting_label,'파일 형식')
            hdr=self.map_format.get().startswith('HDR')
            self.locale.set_text(self.map_help,'2:1 파노라마 한 장 · 원본 해상도 유지\n'+('HDR 형식이며, 원본의 밝기 정보는 늘어나지 않아요.' if hdr else 'HDRI처럼 환경 배경으로 사용할 수 있어요.'))
        else:
            self.cube_size.grid();self.locale.set_text(self.map_setting_label,'한 면 크기')
            self.locale.set_text(self.map_help,'정면 · 우 · 후면 · 좌 · 위 · 아래\n90° 정사각형 PNG 6장을 저장해요.')
        self.locale.set_text(self.save_cube,'360° 환경맵 저장' if environment else '큐브맵 6면 저장')

    def max_width(self):return {'1920px':1920,'3840px':3840,'원본 세부 유지':8192}[self.width.get()]

    def selection_changed(self):
        if not hasattr(self,'save_photo'):return
        self.preview_generation+=1;self.preview_cancel.set();self.frame=None;self.preview_ready=False
        if self.preview_timer:self.root.after_cancel(self.preview_timer);self.preview_timer=None
        if self.preview_future:self.preview_future.cancel()
        if self.image is None or self.canvas.selection is None:
            self.save_photo.configure(state='disabled');self.canvas.footprint=None
            self.preview_image=None;self.preview_text='원하는 영역을 드래그해서 선택하세요.';self.draw_preview();return
        try:
            frame=make_frame(self.canvas.selection,self.canvas.offset,PROJECTIONS[self.projection.get()],self.image.size,ASPECTS[self.aspect.get()])
            width,height=frame.dimensions(self.max_width());self.frame=frame
            self.canvas.footprint=footprint(frame);self.canvas.draw_selection()
            self.selection_info.set(f'선택 {360*(frame.selection[2]-frame.selection[0]):.0f}° · 보정 사진 화각 {frame.hfov:.0f}° · {width} × {height}px · {self.aspect.get()}')
            self.save_photo.configure(state='disabled');self.preview_image=None;self.preview_text='보정 미리보기를 만드는 중…';self.draw_preview()
            self.preview_timer=self.root.after(150,self.request_preview)
        except ValueError as error:
            self.preview_image=None;self.preview_text=str(error);self.draw_preview()
            self.canvas.footprint=None;self.canvas.draw_selection();self.save_photo.configure(state='disabled');self.selection_info.set('영역을 조정하면 보정 미리보기가 갱신됩니다.')

    def request_preview(self):
        self.preview_timer=None
        if self.frame is None:return
        generation=self.preview_generation;frame=self.frame;pixels=self.preview_pixels
        cancel=threading.Event();self.preview_cancel=cancel
        width=min(720,max(64,self.preview.winfo_width()));height=round(width/frame.aspect)
        if height>430:height=430;width=round(height*frame.aspect)
        def work():
            try:self.events.put(('preview',(generation,render(pixels,frame,width,height,cancel))))
            except Cancelled:pass
            except Exception as error:self.events.put(('preview-error',(generation,str(error))))
        self.preview_future=self.pool.submit(work)

    def draw_preview(self):
        if not hasattr(self,'preview'):return
        self.preview.delete('all');w,h=max(2,self.preview.winfo_width()),max(2,self.preview.winfo_height())
        if self.preview_image:
            image=self.preview_image.copy();image.thumbnail((max(1,w-20),max(1,h-20)),Image.Resampling.LANCZOS)
            self.preview_photo=ImageTk.PhotoImage(image);self.preview.create_image(w/2,h/2,image=self.preview_photo)
        else:self.preview.create_text(w/2,h/2,text=self.locale.text(self.preview_text),fill=ui.MUTED,width=max(100,w-40),justify='center',font=('맑은 고딕',11))

    def save_clip(self):
        if self.frame is None or not self.preview_ready or self.busy:return
        frame=self.frame;max_width=self.max_width();output=self.output.get().strip()
        if not output:messagebox.showinfo(self.locale.text('저장 폴더'),self.locale.text('저장 폴더를 선택하세요.'),parent=self.root);return
        self.start_worker(lambda:('saved',save_export(self.image,self.source,output,frame=frame,max_width=max_width,progress=self.progress,cancel=self.cancel)))

    def save_cubemap(self):
        if self.image is None or self.busy:return
        size=int(self.cube_size.get()[:-2]);output=self.output.get().strip()
        if not output:messagebox.showinfo(self.locale.text('저장 폴더'),self.locale.text('저장 폴더를 선택하세요.'),parent=self.root);return
        map_type='environment' if self.map_type.get()=='360° 환경맵' else 'cube'
        map_format='hdr' if self.map_format.get().startswith('HDR') else 'png'
        self.start_worker(lambda:('saved',save_export(self.image,self.source,output,cube_size=size,map_type=map_type,map_format=map_format,progress=self.progress,cancel=self.cancel)))

    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=='progress':
                    stage,done,total,text=value;self.status.set(text)
                    if stage=='download':self.bar['value']=5+90*done/max(total,1)
                    elif stage in {'cube','environment'}:self.bar['value']=100*done/max(total,1)
                    elif stage=='save':self.bar['value']=15
                elif kind=='loaded':
                    if self.image:self.image.close()
                    self.image,self.source=value
                    thumb=self.image.copy();thumb.thumbnail((2048,1024),Image.Resampling.LANCZOS);self.preview_pixels=np.array(thumb);thumb.close()
                    self.canvas.set_source(self.image);self.set_busy(False);self.bar['value']=100
                    self.status.set(f"불러옴 · {self.source.get('date') or '촬영일 미상'} · {self.image.width} × {self.image.height}px · 영역을 선택하세요.")
                elif kind=='saved':
                    self.last_folder,metadata=value;self.set_busy(False);self.bar['value']=100
                    if metadata.get('export_type')=='environment':self.status.set(f"360° 환경맵 저장 완료 · {metadata['format'].upper()} · {metadata['width']} × {metadata['height']}px")
                    else:self.status.set(f"사진 저장 완료 · {metadata['width']} × {metadata['height']}px" if 'projection' in metadata else '큐브맵 6면 저장 완료')
                elif kind=='preview':
                    generation,image=value
                    if generation==self.preview_generation:
                        if self.preview_image:self.preview_image.close()
                        self.preview_image=image;self.preview_ready=True;self.draw_preview();self.save_photo.configure(state='disabled' if self.busy else 'normal')
                    else:image.close()
                elif kind=='preview-error':
                    generation,text=value
                    if generation==self.preview_generation:
                        self.preview_image=None;self.preview_text=text;self.frame=None;self.save_photo.configure(state='disabled');self.draw_preview()
                elif kind=='cancelled':self.set_busy(False);self.bar['value']=0;self.status.set('취소했습니다. 미완성 출력은 정리했습니다.')
                elif kind=='error':
                    self.set_busy(False);self.bar['value']=0;self.status.set('작업을 완료하지 못했습니다.')
                    if not self.close_when_idle:messagebox.showerror(self.locale.text('작업 실패'),self.locale.text(value),parent=self.root)
        except queue.Empty:pass
        if self.close_when_idle and not self.busy:self.close();return
        self.root.after(100,self.poll)

    def close(self):
        if self.busy:
            self.close_when_idle=True;self.cancel.set();self.status.set('작업을 정리한 뒤 창을 닫습니다…');return
        self.preview_cancel.set();self.pool.shutdown(wait=False,cancel_futures=True);self.root.destroy()


def launch(url='',output=None,image=None):
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError,OSError):pass
    ctk.set_appearance_mode('light');ctk.set_default_color_theme('blue')
    root=ctk.CTk();App(root,url,output,image);root.mainloop()
