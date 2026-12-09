"""Panorama overview with a draggable, aspect-locked rectangular selection."""
import tkinter as tk
from PIL import Image,ImageChops,ImageEnhance,ImageTk
import ui_theme as ui


class SelectionCanvas(tk.Canvas):
    def __init__(self,parent,on_change,translator=lambda text:text):
        super().__init__(parent,bg=ui.VIEW,width=1,height=1,highlightthickness=2,highlightbackground=ui.VIEW,highlightcolor=ui.PRIMARY,cursor='crosshair',takefocus=True)
        self.on_change=on_change;self.tr=translator;self.source=None;self.selection=None;self.offset=0.;self.aspect=16/9
        self.photo=None;self.box=(0,0,1,1);self.gesture=None;self.footprint=None;self.enabled=True
        self.display=None;self.dim_photo=None;self.selected_photo=None;self.base_item=None
        self.bind('<Configure>',lambda event:self.redraw())
        self.bind('<ButtonPress-1>',self.press);self.bind('<B1-Motion>',self.drag);self.bind('<ButtonRelease-1>',self.release)
        self.bind('<Return>',lambda event:self.center_selection())
        for key in ['Left','Right','Up','Down']:self.bind('<'+key+'>',self.nudge)

    def center_selection(self):
        if self.source is None or not self.enabled:return
        width=.22;height=width*2/self.aspect
        self.selection=(.5-width/2,.5-height/2,.5+width/2,.5+height/2)
        self.draw_selection();self.on_change()

    def nudge(self,event):
        if not self.selection or not self.enabled:return 'break'
        x0,y0,x1,y1=self.selection;step=.01 if event.state&1 else .002
        dx={'Left':-step,'Right':step}.get(event.keysym,0);dy={'Up':-step,'Down':step}.get(event.keysym,0)
        dx=max(-x0,min(1-x1,dx));dy=max(-y0,min(1-y1,dy))
        self.selection=(x0+dx,y0+dy,x1+dx,y1+dy);self.draw_selection();self.on_change();return 'break'

    def set_source(self,image):
        self.source=image.copy();self.source.thumbnail((2048,1024),Image.Resampling.LANCZOS)
        self.selection=None;self.footprint=None;self.redraw();self.on_change()

    def set_aspect(self,aspect):
        self.aspect=aspect
        if self.selection:
            x0,y0,x1,y1=self.selection;cx,cy=(x0+x1)/2,(y0+y1)/2
            width=x1-x0;height=width*2/aspect
            height=min(height,2*min(cy,1-cy));width=height*aspect/2
            self.selection=(cx-width/2,cy-height/2,cx+width/2,cy+height/2)
        self.redraw();self.on_change()

    def set_offset(self,offset):
        self.offset=float(offset)%1;self.footprint=None;self.redraw();self.on_change()

    def reset(self):
        self.selection=None;self.footprint=None;self.redraw();self.on_change()

    def redraw(self):
        self.delete('all')
        cw,ch=max(2,self.winfo_width()),max(2,self.winfo_height())
        if self.source is None:
            self.create_text(cw/2,ch/2,text=self.tr('스트리트뷰 링크를 불러오면\n여기에 원본 파노라마가 펼쳐져요.'),fill=ui.MUTED,justify='center',font=('맑은 고딕',12));return
        width=min(cw-24,(ch-24)*2);height=width/2
        x,y=(cw-width)/2,(ch-height)/2;self.box=(x,y,width,height)
        image=self.source.resize((max(1,round(width)),max(1,round(height))),Image.Resampling.LANCZOS)
        image=ImageChops.offset(image,-round(self.offset*image.width),0)
        self.display=image;self.photo=ImageTk.PhotoImage(image);self.dim_photo=ImageTk.PhotoImage(ImageEnhance.Brightness(image).enhance(.45))
        self.base_item=self.create_image(x,y,image=self.photo,anchor='nw')
        self.draw_selection()

    def draw_selection(self):
        self.delete('selection')
        if self.base_item:self.itemconfigure(self.base_item,image=self.dim_photo if self.selection else self.photo)
        if not self.selection:return
        x,y,w,h=self.box;u0,v0,u1,v1=self.selection
        a,b,c,d=x+u0*w,y+v0*h,x+u1*w,y+v1*h
        if self.display:
            left,top,right,bottom=round(u0*w),round(v0*h),round(u1*w),round(v1*h)
            if right>left and bottom>top:
                self.selected_photo=ImageTk.PhotoImage(self.display.crop((left,top,right,bottom)))
                self.create_image(x+left,y+top,image=self.selected_photo,anchor='nw',tags='selection')
        self.create_rectangle(a,b,c,d,outline=ui.PRIMARY,width=2,tags='selection')
        for cx,cy in [(a,b),(c,b),(a,d),(c,d)]:self.create_rectangle(cx-5,cy-5,cx+5,cy+5,fill='white',outline=ui.PRIMARY,width=2,tags='selection')
        if self.footprint is not None:
            points=[value for u,v in self.footprint for value in (x+u*w,y+v*h)]
            self.create_line(*points,fill='#FFB252',width=2,tags='selection')

    def uv(self,event):
        x,y,w,h=self.box
        return max(0,min(1,(event.x-x)/w)),max(0,min(1,(event.y-y)/h))

    def press(self,event):
        if self.source is None or not self.enabled:return
        self.focus_set()
        x,y,w,h=self.box
        if not x<=event.x<=x+w or not y<=event.y<=y+h:return
        u,v=self.uv(event)
        if self.selection and not(event.state&1):
            a,b,c,d=self.selection
            corners=[(a,b,c,d),(c,b,a,d),(a,d,c,b),(c,d,a,b)]
            for cx,cy,ax,ay in corners:
                if abs((u-cx)*w)<11 and abs((v-cy)*h)<11:
                    self.gesture=('new',ax,ay);return
            if a<u<c and b<v<d:
                self.gesture=('move',u,v,self.selection);return
        self.gesture=('new',u,v);self.selection=None;self.footprint=None

    def drag(self,event):
        if not self.gesture or not self.enabled:return
        u,v=self.uv(event)
        if self.gesture[0]=='move':
            _,a,b,old=self.gesture;x0,y0,x1,y1=old
            du=max(-x0,min(1-x1,u-a));dv=max(-y0,min(1-y1,v-b))
            self.selection=(x0+du,y0+dv,x1+du,y1+dv)
        else:
            _,a,b=self.gesture;sx=1 if u>=a else -1;sy=1 if v>=b else -1
            width=abs(u-a);height=width*2/self.aspect
            if abs(v-b)>height:height=abs(v-b);width=height*self.aspect/2
            scale=min(1,((1-a) if sx>0 else a)/max(width,1e-9),((1-b) if sy>0 else b)/max(height,1e-9))
            width*=scale;height*=scale
            if min(width,height)<.002:return
            self.selection=(min(a,a+sx*width),min(b,b+sy*height),max(a,a+sx*width),max(b,b+sy*height))
        self.footprint=None;self.draw_selection();self.on_change()

    def release(self,event):
        if self.gesture:self.drag(event)
        self.gesture=None
