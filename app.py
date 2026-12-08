"""Load a panorama, select a box, preview a photograph, then explicitly export."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog,messagebox,ttk

import numpy as np
from PIL import Image,ImageTk

from downloader import Cancelled,load_source
from editor_io import read_image,save_export
from projection import footprint,make_frame,render
from selection_canvas import SelectionCanvas


ASPECTS={'1:1 · 정사각형':1.,'4:3 · 사진':4/3,'3:2 · 사진':1.5,'16:9 · 와이드':16/9,'2:1 · 와이드':2.,'2.35:1 · 시네마':2.35,'2.5:1 · 파노라마 사진':2.5}
PROJECTIONS={'일반 사진 · 직선 유지':'rectilinear','넓은 구도 · 늘어짐 완화':'panini','가로로 길게 · 원통형':'cylindrical'}


class App:
    def __init__(self,root,initial_url='',output=None,initial_image=None):
        self.root=root;self.busy=False;self.events=queue.Queue();self.cancel=threading.Event();self.last_folder=None;self.close_when_idle=False
        self.image=None;self.source={};self.preview_pixels=None;self.frame=None;self.preview_photo=None
        self.preview_generation=0;self.preview_cancel=threading.Event();self.preview_timer=None;self.preview_ready=False
        self.pool=ThreadPoolExecutor(max_workers=1);self.preview_future=None
        root.title('Street View Photo Studio');root.geometry('1440x1360');root.minsize(1180,1160)
        root.configure(bg='#101925');root.protocol('WM_DELETE_WINDOW',self.close)
        style=ttk.Style();style.theme_use('clam')
        style.configure('.',font=('맑은 고딕',10),background='#172334',foreground='#e6eef7')
        style.configure('TFrame',background='#101925');style.configure('TLabel',background='#101925')
        style.configure('Muted.TLabel',foreground='#a7b9cd');style.configure('Title.TLabel',font=('맑은 고딕',18,'bold'))
        style.configure('TButton',padding=(12,8),background='#273b52');style.map('TButton',background=[('active','#34516f')])
        style.configure('Primary.TButton',font=('맑은 고딕',11,'bold'),background='#227ac8',padding=(14,12))
        style.map('Primary.TButton',background=[('active','#3295e9'),('disabled','#273b52')])
        style.configure('TEntry',fieldbackground='#203147',insertcolor='white',padding=7)
        style.configure('TCombobox',fieldbackground='#203147',background='#273b52',padding=5)
        style.map('TCombobox',fieldbackground=[('readonly','#203147')],foreground=[('readonly','#e6eef7')])
        outer=ttk.Frame(root,padding=22);outer.pack(fill='both',expand=True);outer.columnconfigure(0,weight=1)
        ttk.Label(outer,text='스트리트뷰 → 원하는 구도의 사진',style='Title.TLabel').grid(row=0,column=0,sticky='w',pady=(0,12))
        links=ttk.Frame(outer);links.grid(row=1,column=0,sticky='ew');links.columnconfigure(0,weight=1)
        self.url=tk.StringVar(value=initial_url)
        self.entry=ttk.Entry(links,textvariable=self.url);self.entry.grid(row=0,column=0,sticky='ew')
        self.load_button=ttk.Button(links,text='링크로 불러오기',command=self.load_link);self.load_button.grid(row=0,column=1,padx=(8,0))
        options=ttk.Frame(outer);options.grid(row=2,column=0,sticky='ew',pady=10);options.columnconfigure(3,weight=1)
        ttk.Label(options,text='원본 품질').grid(row=0,column=0,padx=(0,8))
        self.quality=ttk.Combobox(options,values=['빠르게 (3)','표준 (4)','최대 (5)'],state='readonly',width=12);self.quality.set('표준 (4)');self.quality.grid(row=0,column=1)
        ttk.Label(options,text='좌우 회전').grid(row=0,column=2,padx=(22,8))
        self.rotation=ttk.Scale(options,from_=0,to=360,command=self.rotate);self.rotation.grid(row=0,column=3,sticky='ew')
        self.rotation_label=ttk.Label(options,text='0°',width=5);self.rotation_label.grid(row=0,column=4,padx=8)
        self.reset_button=ttk.Button(options,text='영역 다시 선택',command=lambda:self.canvas.reset());self.reset_button.grid(row=0,column=5,padx=(0,8))
        self.status=tk.StringVar(value='링크로 불러온 뒤, 사진 위에서 드래그해 원하는 영역을 선택하세요.')
        ttk.Label(outer,textvariable=self.status,wraplength=1300).grid(row=3,column=0,sticky='w',pady=(0,7))
        self.bar=ttk.Progressbar(outer,maximum=100);self.bar.grid(row=4,column=0,sticky='ew',pady=(0,10))
        self.canvas=SelectionCanvas(outer,self.selection_changed);self.canvas.grid(row=5,column=0,sticky='nsew');outer.rowconfigure(5,weight=3,minsize=350)
        self.selection_info=tk.StringVar(value='청록색 박스: 선택 영역 · 금색 테두리: 보정 후 실제 저장 범위')
        ttk.Label(outer,textvariable=self.selection_info,style='Muted.TLabel').grid(row=6,column=0,sticky='w',pady=8)
        bottom=ttk.Frame(outer);bottom.grid(row=7,column=0,sticky='nsew');bottom.columnconfigure(1,weight=1);bottom.rowconfigure(0,weight=1);outer.rowconfigure(7,weight=2,minsize=265)
        tools=ttk.Frame(bottom,padding=(0,0,18,0));tools.grid(row=0,column=0,sticky='nsw')
        ttk.Label(tools,text='사진 화면비').grid(row=0,column=0,sticky='w')
        self.aspect=ttk.Combobox(tools,values=list(ASPECTS),state='readonly',width=25);self.aspect.set('16:9 · 와이드');self.aspect.grid(row=1,column=0,sticky='ew',pady=(5,10));self.aspect.bind('<<ComboboxSelected>>',self.change_aspect)
        self.projection=ttk.Combobox(tools,values=list(PROJECTIONS),state='readonly',width=25);self.projection.set('일반 사진 · 직선 유지');self.projection.grid(row=2,column=0,sticky='ew');self.projection.bind('<<ComboboxSelected>>',lambda event:self.selection_changed())
        resolution=ttk.Frame(tools);resolution.grid(row=3,column=0,sticky='ew',pady=(10,10))
        ttk.Label(resolution,text='최대 너비').pack(side='left')
        self.width=ttk.Combobox(resolution,values=['1920px','3840px','원본 세부 유지'],state='readonly',width=14);self.width.set('3840px');self.width.pack(side='right');self.width.bind('<<ComboboxSelected>>',lambda event:self.selection_changed())
        self.save_photo=ttk.Button(tools,text='선택 영역 사진 저장',style='Primary.TButton',command=self.save_clip,state='disabled');self.save_photo.grid(row=4,column=0,sticky='ew',pady=(0,12))
        cubes=ttk.Frame(tools);cubes.grid(row=5,column=0,sticky='ew')
        self.cube_size=ttk.Combobox(cubes,values=['1024px','1280px','2048px'],state='readonly',width=9);self.cube_size.set('1280px');self.cube_size.pack(side='left')
        self.save_cube=ttk.Button(cubes,text='큐브맵 6면 저장',command=self.save_cubemap,state='disabled');self.save_cube.pack(side='right')
        ttk.Label(tools,text='큐브맵은 불러온 원본 전체를 사용합니다.',style='Muted.TLabel').grid(row=6,column=0,sticky='w',pady=(8,0))
        self.preview=tk.Canvas(bottom,bg='#0b1320',highlightthickness=1,highlightbackground='#314459');self.preview.grid(row=0,column=1,sticky='nsew')
        self.preview.bind('<Configure>',lambda event:self.draw_preview())
        self.preview_image=None;self.preview_text='영역을 선택하면 보정 결과가 여기에 표시됩니다.'
        paths=ttk.Frame(outer);paths.grid(row=8,column=0,sticky='ew',pady=(12,7));paths.columnconfigure(1,weight=1)
        ttk.Label(paths,text='저장 폴더').grid(row=0,column=0,padx=(0,9));self.output=tk.StringVar(value=str(output or Path.home()/'Downloads'/'StreetView'))
        self.output_entry=ttk.Entry(paths,textvariable=self.output);self.output_entry.grid(row=0,column=1,sticky='ew')
        self.browse=ttk.Button(paths,text='변경',command=self.choose_folder);self.browse.grid(row=0,column=2,padx=8)
        self.open_folder_button=ttk.Button(paths,text='저장 폴더 열기',command=self.open_folder,state='disabled');self.open_folder_button.grid(row=0,column=3)
        ttk.Label(outer,text='박스 안 드래그: 이동 · 모서리: 크기 조절 · Shift+드래그: 새 영역 · 좌우 회전: 파노라마 이음새 이동',style='Muted.TLabel').grid(row=9,column=0,sticky='w')
        root.after(100,self.poll)
        if initial_image:root.after(200,lambda:self.load_local(initial_image))

    def choose_folder(self):
        selected=filedialog.askdirectory(parent=self.root,title='저장 폴더 선택')
        if selected:self.output.set(selected)

    def open_folder(self):
        if self.last_folder and self.last_folder.is_dir():os.startfile(self.last_folder)

    def set_busy(self,busy):
        self.busy=busy;self.canvas.enabled=not busy
        for widget in [self.entry,self.load_button,self.browse,self.output_entry,self.rotation,self.reset_button]:widget.configure(state='disabled' if busy else 'normal')
        for widget in [self.aspect,self.projection,self.width,self.quality,self.cube_size]:widget.configure(state='disabled' if busy else 'readonly')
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
        if not url:messagebox.showinfo('주소가 필요해요','스트리트뷰 링크를 붙여 넣어 주세요.',parent=self.root);return
        zoom=int(self.quality.get()[-2])
        self.start_worker(lambda:('loaded',load_source(url,zoom,self.progress,self.cancel)))

    def load_local(self,path):
        self.status.set('파노라마 이미지를 읽는 중…');self.start_worker(lambda:('loaded',read_image(path)))

    def rotate(self,value):
        self.rotation_label.configure(text=f'{float(value):.0f}°')
        if hasattr(self,'canvas'):self.canvas.set_offset(float(value)/360)

    def change_aspect(self,event=None):self.canvas.set_aspect(ASPECTS[self.aspect.get()])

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
        else:self.preview.create_text(w/2,h/2,text=self.preview_text,fill='#abc1d6',width=max(100,w-40),justify='center',font=('맑은 고딕',11))

    def save_clip(self):
        if self.frame is None or not self.preview_ready or self.busy:return
        frame=self.frame;max_width=self.max_width();output=self.output.get().strip()
        if not output:messagebox.showinfo('저장 폴더','저장 폴더를 선택하세요.',parent=self.root);return
        self.start_worker(lambda:('saved',save_export(self.image,self.source,output,frame=frame,max_width=max_width,progress=self.progress,cancel=self.cancel)))

    def save_cubemap(self):
        if self.image is None or self.busy:return
        size=int(self.cube_size.get()[:-2]);output=self.output.get().strip()
        if not output:messagebox.showinfo('저장 폴더','저장 폴더를 선택하세요.',parent=self.root);return
        self.start_worker(lambda:('saved',save_export(self.image,self.source,output,cube_size=size,progress=self.progress,cancel=self.cancel)))

    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=='progress':
                    stage,done,total,text=value;self.status.set(text)
                    if stage=='download':self.bar['value']=5+90*done/max(total,1)
                    elif stage=='cube':self.bar['value']=100*done/max(total,1)
                    elif stage=='save':self.bar['value']=15
                elif kind=='loaded':
                    if self.image:self.image.close()
                    self.image,self.source=value
                    thumb=self.image.copy();thumb.thumbnail((2048,1024),Image.Resampling.LANCZOS);self.preview_pixels=np.array(thumb);thumb.close()
                    self.canvas.set_source(self.image);self.set_busy(False);self.bar['value']=100
                    self.status.set(f"불러옴 · {self.source.get('date') or '촬영일 미상'} · {self.image.width} × {self.image.height}px · 영역을 선택하세요.")
                elif kind=='saved':
                    self.last_folder,metadata=value;self.set_busy(False);self.bar['value']=100
                    self.status.set(f"사진 저장 완료 · {metadata['width']} × {metadata['height']}px" if 'projection' in metadata else '큐브맵 6면 저장 완료')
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
                    if not self.close_when_idle:messagebox.showerror('작업 실패',value,parent=self.root)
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
    root=tk.Tk();App(root,url,output,image);root.mainloop()
