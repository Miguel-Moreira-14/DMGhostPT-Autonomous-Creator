"""Small Tk controls scoped to the Clipper editor."""
import tkinter as tk
from pathlib import Path
from PIL import Image,ImageTk


class Rail(tk.Canvas):
    def __init__(self,parent,command,orient="vertical"):
        self.vertical=orient=="vertical"
        super().__init__(parent,bg="#111928",width=10,height=10,highlightthickness=0)
        self.command=command
        self.span=(0.,1.)
        self.bind("<Configure>",lambda e:self.draw())
        self.bind("<ButtonPress-1>",self.press)
        self.bind("<B1-Motion>",self.move)

    def set(self,a,b):
        self.span=float(a),float(b)
        self.draw()

    def extent(self):
        return max(1,self.winfo_height() if self.vertical else self.winfo_width())

    def draw(self):
        self.delete("all")
        a,b=self.span
        if b-a>=.9999:
            return
        length=self.extent()
        box=(2,a*length,8,b*length) if self.vertical else (a*length,2,b*length,8)
        self.create_rectangle(*box,fill="#52647f",activefill="#50c5be",outline="")

    def relative(self,e):
        return (e.y if self.vertical else e.x)/self.extent()

    def press(self,e):
        a,b=self.span
        pos=self.relative(e)
        self.anchor=pos-a if a<=pos<=b else (b-a)*.5
        self.move(e)

    def move(self,e):
        self.command("moveto",max(0,self.relative(e)-self.anchor))


class MediaBin(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,bg="#0b1019",height=70,width=100,highlightthickness=0)
        self.paths=[]
        self.pictures={}
        self.selected=None
        self.bind("<Configure>",lambda e:self.draw())
        self.bind("<Button-1>",self.choose)
        self.bind("<MouseWheel>",lambda e:self.yview_scroll(-int(e.delta/120),"units"))
        self.configure(yscrollincrement=25)

    def add(self,path):
        self.paths.append(path)
        if self.selected is None:
            self.selected=0
        # The dashboard already maintains a thumbnail cache for its gallery.
        try:
            from dashboard import clip_thumbnail_cache_path
            cached=clip_thumbnail_cache_path(path)
            if cached.is_file():
                with Image.open(cached) as raw:
                    image=raw.convert("RGB")
                    image.thumbnail((62,38))
                    self.pictures[path]=ImageTk.PhotoImage(image,master=self)
        except (OSError,ImportError):
            pass
        self.draw()

    def choose(self,e):
        i=int(self.canvasy(e.y)//51)
        if 0<=i<len(self.paths):
            self.selected=i
            self.draw()

    def draw(self):
        self.delete("all")
        width=self.winfo_width()
        self.configure(scrollregion=(0,0,width,51*len(self.paths)))
        if not self.paths:
            self.create_text(10,14,text="Importa clips ou grava\nno teleponto.",anchor="nw",fill="#a0afc6",font=("Segoe UI",9))
        for i,path in enumerate(self.paths):
            y=i*51
            self.create_rectangle(1,y+1,width-1,y+49,fill="#202f45" if i==self.selected else "#141f2f",
                                  outline="#41dec8" if i==self.selected else "#172134")
            self.create_rectangle(6,y+6,68,y+44,fill="#070b11",outline="")
            if path in self.pictures:
                self.create_image(37,y+25,image=self.pictures[path])
            else:
                self.create_text(37,y+25,text="▶",fill="#5d779a")
            name=Path(path).name
            name=name if len(name)<=30 else name[:13]+"…"+name[-15:]
            self.create_text(74,y+25,anchor="w",text=name,width=max(20,width-80),font=("Segoe UI",8),fill="#eaf1fa")

    def curselection(self):
        return () if self.selected is None else (self.selected,)

