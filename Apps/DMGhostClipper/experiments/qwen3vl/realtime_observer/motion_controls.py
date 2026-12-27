"""Inspector and direct manipulation of source coordinates."""
from pathlib import Path
from tkinter import messagebox, filedialog
from PIL import ImageDraw
import clip_effects as fx
import portrait_mask as ai
from clip_render import FLAGS


class Motion:
    def effects_form(self,c,row,label,button):
        f=self.field
        if self.tab=="MOVIMENTO":
            label(row(self.panel),"Clica no original para posicionar o centro.")
            f("cx","Centro X (%)",c.cx)
            f("cy","Centro Y (%)",c.cy)
            f("zoom","Zoom  ·  1 – 3 ×",c.zoom)
            line=row(self.panel)
            button(line,"◆ Marcar",self.mark)
            button(line,"Anterior",lambda:self.jump_key(-1))
            button(line,"Seguinte",lambda:self.jump_key(1))
            line=row(self.panel)
            button(line,"Remover ponto",self.drop_key)
            button(line,"Limpar pontos",self.clear_keys)
            button(row(self.panel),"Seguir alvo a partir daqui",self.follow,"#b31d3d")
            label(row(self.panel),f"{len(c.keys)} pontos  •  Usa zoom > 1 ou uma máscara.")
        if self.tab=="MÁSCARA":
            f("mask","Forma / efeito",c.mask,fx.MASKS)
            f("mw","Largura (%)",c.mw)
            f("mh","Altura (%)",c.mh)
            f("feather","Suavização  ·  0 – 20",c.feather)
            f("cx","Centro X (%)",c.cx)
            f("cy","Centro Y (%)",c.cy)
            label(row(self.panel),"A máscara segue os pontos de Movimento.")
        if self.tab=="FUNDO":
            line=row(self.panel)
            button(line,"Recortar pessoa",lambda:self.portrait(ai.PERSON),"#b31d3d")
            button(line,"Desfocar fundo",lambda:self.portrait(ai.BLUR))
            f("key","Remover",c.key,fx.KEYS)
            f("keycolor","Cor original  ·  HEX",c.keycolor)
            f("tolerance","Tolerância  ·  0,01 – 1",c.tolerance)
            f("back","Substituir por",c.back,fx.BACKS)
            line=row(self.panel)
            button(line,"+ Imagem de fundo",lambda:self.choose_backdrop(True))
            button(line,"Usar cor",lambda:self.choose_backdrop(False))
            if c.backdrop:
                label(row(self.panel),Path(c.backdrop).name[:38])
            if c.key in (ai.BLUR,ai.PERSON):
                label(row(self.panel),"IA local • máscara em data/editor/masks")
                return
            label(row(self.panel),"Clica no original para escolher a cor.")
            label(row(self.panel),"Fundo fixo usa o primeiro quadro do corte.")
            label(row(self.panel),"Começa com o cenário vazio e câmara fixa.")
        if self.tab=="TRANSIÇÃO":
            f("transition","Para o próximo clip",c.transition,fx.TRANSITIONS)
            f("seconds","Duração  ·  0,1 – 3 s",c.seconds)
            if self.index+1==len(self.project.cuts):
                label(row(self.panel),"Acrescenta outro clip a seguir para a ativar.")
            else:
                d=fx.overlap(self.project.cuts,self.index)
                label(row(self.panel),f"Sobreposição aplicada  •  {d:.3f} s")
                label(row(self.panel),"Limite de 45% do menor dos dois clips.")
                label(row(self.panel),"O áudio acompanha a transição.")

    def choose_backdrop(self,photo):
        if not self.apply():
            return
        path=filedialog.askopenfilename(parent=self,title="Imagem de fundo",
                    filetypes=[("Imagens","*.jpg *.jpeg *.png *.webp")]) if photo else ""
        if photo and not path:
            return
        self.record()
        self.cut.backdrop=path
        self.refresh()
        self.note("Fundo definido. Escolhe um modo de remoção ou uma máscara para o revelar.")

    def cursor_time(self):
        return round(min(self.cut.end,max(self.cut.start,self.cut.start+
                         (self.position-self.offset())*self.cut.speed)),5)

    def point(self):
        c=self.cut
        return fx.at(c.keys,self.cursor_time()) if c.keys else (c.cx,c.cy,c.zoom)

    def select_target(self,event):
        if self.cut and self.tab=="FUNDO" and self.cut.key in (ai.BLUR,ai.PERSON):
            return
        if not self.cut or self.job or self.player or self.tab not in ("MOVIMENTO","MÁSCARA","FUNDO"):
            return
        if self.preview:
            self.invalidate()
            self.still()
            self.note("De volta ao original • clica novamente para escolher o alvo.")
            return
        if not getattr(self,"original",None) or self.original_key!=self.serial:
            self.note("Aguarda a imagem original antes de escolher o alvo.")
            return
        img=self.original
        x=(event.x-(self.screen.winfo_width()-self.photo.width())/2)/self.photo.width()
        y=(event.y-(self.screen.winfo_height()-self.photo.height())/2)/self.photo.height()
        if not (0<=x<1 and 0<=y<1):
            return
        if self.tab=="FUNDO":
            rgb=img.getpixel((int(x*img.width),int(y*img.height)))
            self.fields["keycolor"].set("%02x%02x%02x"%rgb)
            self.fields["key"].set("Cor escolhida")
            self.note("Cor selecionada • ajusta a tolerância e aplica.")
        else:
            self.fields["cx"].set(str(round(100*x,2)))
            self.fields["cy"].set(str(round(100*y,2)))
            self.note("Alvo selecionado • marca um ponto ou inicia o seguimento em Movimento.")
        self.show_target(x,y)

    def show_target(self,x,y):
        img=self.original.copy()
        draw=ImageDraw.Draw(img)
        px,py=x*img.width,y*img.height
        if self.tab=="MÁSCARA":
            rx,ry=self.cut.mw*img.width/200,self.cut.mh*img.height/200
            shape=draw.rectangle if self.cut.mask=="Retângulo" else draw.ellipse
            shape((px-rx,py-ry,px+rx,py+ry),outline="#44e1bb",width=2)
        draw.ellipse((px-8,py-8,px+8,py+8),outline="#44e1bb",width=2)
        draw.line((px-12,py,px+12,py),fill="white")
        draw.line((px,py-12,px,py+12),fill="white")
        self.show(img)

    def mark(self):
        coords=[self.fields[k].get() for k in ("cx","cy","zoom")]
        if not self.apply():
            return
        self.record()
        c=self.cut
        t=self.cursor_time()
        c.keys=sorted([p for p in c.keys if abs(p[0]-t)>.005]+[[t,*[float(v.replace(",",".")) for v in coords]]])
        self.refresh()
        self.note(f"Keyframe guardado aos {t:.2f} s no original.")

    def jump_key(self,direction):
        if not self.apply():
            return
        t=self.cursor_time()
        options=[k for k in self.cut.keys if self.cut.start<=k[0]<self.cut.end and (k[0]-t)*direction>.005]
        if options:
            k=options[0 if direction>0 else -1]
            self.go(self.offset()+(k[0]-self.cut.start)/self.cut.speed)
            self.form()

    def drop_key(self):
        if not self.apply():
            return
        keep=[k for k in self.cut.keys if abs(k[0]-self.cursor_time())>.005]
        if len(keep)!=len(self.cut.keys):
            self.record()
            self.cut.keys=keep
            self.refresh()
        else:
            self.note("Usa Anterior ou Seguinte para escolher um ponto.")

    def clear_keys(self):
        if self.apply() and self.cut.keys:
            self.record()
            self.cut.keys=[]
            self.refresh()

    def follow(self):
        if not self.apply():
            return
        c=self.cut
        start=self.cursor_time()
        if c.keys and not messagebox.askyesno("Tracking","Substituir os pontos a partir deste instante?",parent=self):
            return
        if c.zoom==1 and c.mask=="Sem máscara":
            self.note("Aumenta o zoom ou escolhe uma máscara para tornar o seguimento visível.")
            return
        def done(result):
            points,lost=result
            self.record()
            c.keys=[k for k in c.keys if k[0]<start-.005]+points
            self.refresh()
            self.note(f"{len(points)} pontos • até {points[-1][0]:.2f} s • "+
                      ("alvo perdido, posição mantida. Revê o resultado." if lost else "confirma o trajeto na montagem."))
        self.work("Tracking local • a seguir o alvo por contraste…",
                  lambda j:fx.track(j,c,start,c.cx,c.cy,FLAGS),done)

