import tkinter as tk
import math


class IlhaStark:
    def __init__(self, tempo_auto_fechar_ms: int = 8000) -> None:
        self.root = tk.Tk()
        self.tempo_auto_fechar_ms = tempo_auto_fechar_ms
        self._after_fechar: str | None = None
        self._anim_id: str | None = None
        self._fase = 0.0
        self._piscar = 0
        self._estado = "oculto"
        self._tem_card = False

        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.cor_bg = "#0b0f19"
        self.cor_transp = "#010101"
        self.root.configure(bg=self.cor_transp)
        self.root.attributes("-transparentcolor", self.cor_transp)

        self.largura = 380
        self.altura_base = 58
        self.altura_card = 132
        self._posicionar(self.altura_base)

        self.canvas = tk.Canvas(
            self.root,
            width=self.largura,
            height=self.altura_card,
            bg=self.cor_transp,
            highlightthickness=0,
        )
        self.canvas.pack()

        self._desenhar_fundo("#38bdf8", self.altura_base)

        # Rosto / Avatar do Stark à esquerda
        self.rosto_circulo = self.canvas.create_oval(
            14, 11, 50, 47, outline="#38bdf8", width=2, fill="#0f172a"
        )
        self.olho_esq = self.canvas.create_oval(22, 23, 27, 29, fill="#38bdf8", outline="")
        self.olho_dir = self.canvas.create_oval(37, 23, 42, 29, fill="#38bdf8", outline="")
        self.boca = self.canvas.create_line(
            25, 37, 39, 37, width=2.5, capstyle=tk.ROUND, fill="#38bdf8"
        )

        # Texto principal da barra
        self.label_texto = self.canvas.create_text(
            62, 29, text="Stark pronto", anchor="w", fill="#f1f5f9", font=("Segoe UI", 10, "bold")
        )

        # Card expansível (hora / calendário / clima)
        self.card_titulo = self.canvas.create_text(
            22, 74, text="", anchor="w", fill="#94a3b8", font=("Segoe UI", 9, "bold"), state="hidden"
        )
        self.card_valor = self.canvas.create_text(
            22, 100, text="", anchor="w", fill="#f8fafc", font=("Segoe UI", 16, "bold"), state="hidden"
        )
        self.card_detalhe = self.canvas.create_text(
            358, 100, text="", anchor="e", fill="#cbd5e1", font=("Segoe UI", 9), state="hidden"
        )

        self.root.withdraw()

    def _posicionar(self, altura: int) -> None:
        x = (self.root.winfo_screenwidth() - self.largura) // 2
        self.root.geometry(f"{self.largura}x{altura}+{x}+14")

    def _desenhar_fundo(self, cor_borda: str, altura: int) -> None:
        r = 22
        x1, y1, x2, y2 = 4, 4, self.largura - 4, altura - 4
        pontos = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        self.canvas.create_polygon(
            pontos, smooth=True, fill=self.cor_bg, outline=cor_borda, width=1.5, tags="fundo"
        )
        self.canvas.tag_lower("fundo")

    def _cor_por_estado(self, estado: str) -> str:
        return {
            "ouvindo": "#38bdf8",
            "pensando": "#f59e0b",
            "falando": "#22c55e",
        }.get(estado, "#38bdf8")

    def _animar(self) -> None:
        if self._estado == "oculto":
            return
        cor = self._cor_por_estado(self._estado)
        self._fase += 0.42 if self._estado == "falando" else 0.16
        self._piscar = (self._piscar + 1) % 75

        self.canvas.itemconfig(self.rosto_circulo, outline=cor)
        self.canvas.itemconfig(self.olho_esq, fill=cor)
        self.canvas.itemconfig(self.olho_dir, fill=cor)
        self.canvas.itemconfig(self.boca, fill=cor)

        if self._piscar in (0, 1, 2):
            self.canvas.coords(self.olho_esq, 22, 26, 27, 27)
            self.canvas.coords(self.olho_dir, 37, 26, 42, 27)
        else:
            self.canvas.coords(self.olho_esq, 22, 23, 27, 29)
            self.canvas.coords(self.olho_dir, 37, 23, 42, 29)

        if self._estado == "falando":
            amp = abs(math.sin(self._fase)) * 4
            self.canvas.coords(self.boca, 25, 37 - amp * 0.4, 39, 37 + amp * 0.4)
            self.canvas.itemconfig(self.boca, width=2.5 + amp * 0.5)
        elif self._estado == "pensando":
            desloc = math.sin(self._fase) * 3
            self.canvas.coords(self.boca, 27 + desloc, 37, 37 + desloc, 37)
            self.canvas.itemconfig(self.boca, width=2.5)
        else:
            self.canvas.coords(self.boca, 25, 37, 39, 37)
            self.canvas.itemconfig(self.boca, width=2.5)

        self._anim_id = self.root.after(45, self._animar)

    def _ocultar_card(self) -> None:
        self._tem_card = False
        for item in (self.card_titulo, self.card_valor, self.card_detalhe):
            self.canvas.itemconfig(item, state="hidden")

    def atualizar(self, estado: str, texto: str, auto_fechar: bool = True) -> None:
        self._estado = estado
        cor = self._cor_por_estado(estado)
        self._ocultar_card()
        self._posicionar(self.altura_base)
        self.canvas.delete("fundo")
        self._desenhar_fundo(cor, self.altura_base)
        self.canvas.itemconfig(self.label_texto, text=texto)
        self._mostrar(auto_fechar)

    def mostrar_card(
        self, estado: str, texto_barra: str, titulo: str, valor: str, detalhe: str = "", auto_fechar: bool = True
    ) -> None:
        self._estado = estado
        self._tem_card = True
        cor = self._cor_por_estado(estado)
        self._posicionar(self.altura_card)
        self.canvas.delete("fundo")
        self._desenhar_fundo(cor, self.altura_card)
        self.canvas.itemconfig(self.label_texto, text=texto_barra)

        self.canvas.itemconfig(self.card_titulo, text=titulo, state="normal")
        self.canvas.itemconfig(self.card_valor, text=valor, state="normal")
        self.canvas.itemconfig(self.card_detalhe, text=detalhe, state="normal")
        self._mostrar(auto_fechar)

    def _mostrar(self, auto_fechar: bool) -> None:
        if self._after_fechar is not None:
            self.root.after_cancel(self._after_fechar)
            self._after_fechar = None

        self.root.deiconify()
        if self._anim_id is None:
            self._animar()

        if auto_fechar:
            self._after_fechar = self.root.after(
                self.tempo_auto_fechar_ms, self.esconder
            )

    def esconder(self) -> None:
        self._estado = "oculto"
        self._ocultar_card()
        if self._anim_id is not None:
            self.root.after_cancel(self._anim_id)
            self._anim_id = None
        self.root.withdraw()

    def rodar(self) -> None:
        self.root.mainloop()