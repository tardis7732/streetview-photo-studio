"""Shared light desktop palette and readable Korean typography."""
import customtkinter as ctk
import tkinter as tk

BG='#F2F4F6'
SURFACE='#FFFFFF'
TEXT='#191F28'
MUTED='#566274'
LINE='#D5DBE3'
PRIMARY='#2563D9'
PRIMARY_HOVER='#1D4EAE'
TINT='#EAF1FF'
VIEW='#E8ECF1'
ACCENT='#AD5700'


def font(size=13,bold=False):return ctk.CTkFont(family='맑은 고딕',size=size,weight='bold' if bold else 'normal')


def label(parent,text='',*,size=13,bold=False,muted=False,**kwargs):
    return ctk.CTkLabel(parent,text=text,font=font(size,bold),text_color=MUTED if muted else TEXT,anchor='w',**kwargs)


def button(parent,text,command,*,primary=False,**kwargs):
    return ctk.CTkButton(parent,text=text,command=command,height=42,corner_radius=10,font=font(13,True),
        fg_color=PRIMARY if primary else TINT,hover_color=PRIMARY_HOVER if primary else '#D9E6FF',
        text_color='white' if primary else PRIMARY,text_color_disabled='#67758A',**kwargs)


def combo(parent,values,value,command=None,**kwargs):
    widget=ctk.CTkComboBox(parent,values=values,state='readonly',height=38,corner_radius=9,font=font(),
        dropdown_font=font(),fg_color=SURFACE,text_color=TEXT,border_color=LINE,border_width=1,
        button_color=BG,button_hover_color='#E1E6ED',dropdown_fg_color=SURFACE,dropdown_text_color=TEXT,
        dropdown_hover_color=TINT,command=command,**kwargs)
    widget.set(value)
    return widget


class MapChoice(ctk.CTkFrame):
    """Two explicit, keyboard-focusable export choices with native radio state."""
    def __init__(self,parent,command):
        super().__init__(parent,fg_color=BG,corner_radius=10)
        self.value=tk.StringVar(value='큐브맵 6면');self.buttons=[]
        for column,text in enumerate(['큐브맵 6면','360° 환경맵']):
            self.columnconfigure(column,weight=1)
            radio=ctk.CTkRadioButton(self,text=text,value=text,variable=self.value,
                command=lambda:command(self.get()),font=font(12,True),text_color=TEXT,
                text_color_disabled=MUTED,fg_color=PRIMARY,hover_color=PRIMARY_HOVER,border_color=MUTED,
                radiobutton_width=18,radiobutton_height=18,border_width_unchecked=2,width=110,height=38)
            radio.grid(row=0,column=column,padx=8,pady=4);self.buttons.append(radio)

    def get(self):return self.value.get()

    def set(self,value):self.value.set(value)

    def configure(self,**kwargs):
        state=kwargs.pop('state',None)
        if state is not None:
            for radio in self.buttons:radio.configure(state=state)
        super().configure(**kwargs)
