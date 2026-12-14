"""Ponto de entrada e interface gráfica (Tkinter) do extrator de documentos de auditoria."""

import json
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, scrolledtext, ttk

from cliente_gemini import consultar_gemini, salvar_resultado_json
from config import (
    TEMPERATURA_PADRAO,
    TOP_K_PADRAO,
    TOP_P_PADRAO,
    obter_modelos_disponiveis,
    obter_pasta_downloads,
)
from leitor_documentos import extrair_textos_multiplos_documentos
from prompts import TipoDocumento, listar_tipos_disponiveis, montar_prompt_extracao
from revisao_json import SessaoRevisao, salvar_revisao_e_historico


class AplicacaoAuditoria(tk.Tk):
    """Janela principal para seleção de parâmetros, execução da análise e revisão do JSON."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Extrator de Documentos de Auditoria (Gemini)")
        self.geometry("1140x720")
        self.minsize(920, 600)

        self._mapa_rotulo_para_tipo: dict[str, TipoDocumento] = {
            tipo.value: tipo for tipo in listar_tipos_disponiveis()
        }

        self._var_tipo_doc = tk.StringVar()
        self._var_modelo = tk.StringVar()
        self._var_temperatura = tk.DoubleVar(value=TEMPERATURA_PADRAO)
        self._var_top_p = tk.DoubleVar(value=TOP_P_PADRAO)
        self._var_top_k = tk.IntVar(value=TOP_K_PADRAO)
        self._caminhos_arquivos: list[Path] = []
        self._var_status = tk.StringVar(value="Pronto para iniciar.")

        self._sessao_revisao: SessaoRevisao | None = None
        self._var_campo_revisao = tk.StringVar()
        self._var_nova_frase = tk.StringVar()
        self._var_resumo_revisao = tk.StringVar(
            value="Processe um documento para revisar as frases geradas pela IA."
        )
        self._fonte_normal = tkfont.Font(family="Segoe UI", size=9)
        self._fonte_removida = tkfont.Font(family="Segoe UI", size=9, overstrike=True)

        self._construir_interface()
        self._preencher_valores_iniciais()

    def _construir_interface(self) -> None:
        """Monta os componentes visuais da janela."""
        quadro_principal = ttk.Frame(self, padding=16)
        quadro_principal.pack(fill=tk.BOTH, expand=True)

        # --- Bloco 1: Configurações de Extração ---
        quadro_config = ttk.LabelFrame(quadro_principal, text="Parâmetros da Extração", padding=12)
        quadro_config.pack(fill=tk.X, pady=(0, 12))
        quadro_config.columnconfigure(1, weight=1)

        # Tipo de Documento
        ttk.Label(quadro_config, text="Tipo de Documento:").grid(
            row=0, column=0, sticky=tk.W, padx=(0, 8), pady=6
        )
        self._combo_tipo_doc = ttk.Combobox(
            quadro_config,
            textvariable=self._var_tipo_doc,
            values=list(self._mapa_rotulo_para_tipo.keys()),
            state="readonly",
        )
        self._combo_tipo_doc.grid(row=0, column=1, columnspan=2, sticky=tk.EW, pady=6)

        # Modelo Gemini
        ttk.Label(quadro_config, text="Modelo Gemini:").grid(
            row=1, column=0, sticky=tk.W, padx=(0, 8), pady=6
        )
        self._combo_modelo = ttk.Combobox(
            quadro_config,
            textvariable=self._var_modelo,
            values=[],
            state="readonly",
        )
        self._combo_modelo.grid(row=1, column=1, columnspan=2, sticky=tk.EW, pady=6)

        # Arquivos de Referência (.docx / .pdf)
        ttk.Label(quadro_config, text="Documentos (.docx/.pdf):").grid(
            row=2, column=0, sticky=tk.NW, padx=(0, 8), pady=6
        )
        self._lista_arquivos = tk.Listbox(quadro_config, height=4)
        self._lista_arquivos.grid(row=2, column=1, sticky=tk.EW, padx=(0, 8), pady=6)

        quadro_botoes_arquivo = ttk.Frame(quadro_config)
        quadro_botoes_arquivo.grid(row=2, column=2, sticky=tk.NE, pady=6)

        self._btn_adicionar = ttk.Button(
            quadro_botoes_arquivo,
            text="Adicionar Arquivos...",
            command=self._adicionar_arquivos,
        )
        self._btn_adicionar.pack(fill=tk.X, pady=(0, 4))

        self._btn_limpar = ttk.Button(
            quadro_botoes_arquivo,
            text="Limpar Lista",
            command=self._limpar_arquivos,
        )
        self._btn_limpar.pack(fill=tk.X)

        # Parâmetros de Geração
        ttk.Label(quadro_config, text="Geração:").grid(
            row=3, column=0, sticky=tk.W, padx=(0, 8), pady=6
        )
        quadro_parametros = ttk.Frame(quadro_config)
        quadro_parametros.grid(row=3, column=1, columnspan=2, sticky=tk.EW, pady=6)

        ttk.Label(quadro_parametros, text="Temperatura:").pack(side=tk.LEFT, padx=(0, 4))
        self._spin_temperatura = ttk.Spinbox(
            quadro_parametros,
            from_=0.0,
            to=1.0,
            increment=0.05,
            textvariable=self._var_temperatura,
            width=6,
            format="%.2f",
        )
        self._spin_temperatura.pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(quadro_parametros, text="Top-P:").pack(side=tk.LEFT, padx=(0, 4))
        self._spin_top_p = ttk.Spinbox(
            quadro_parametros,
            from_=0.1,
            to=1.0,
            increment=0.05,
            textvariable=self._var_top_p,
            width=6,
            format="%.2f",
        )
        self._spin_top_p.pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(quadro_parametros, text="Top-K:").pack(side=tk.LEFT, padx=(0, 4))
        self._spin_top_k = ttk.Spinbox(
            quadro_parametros,
            from_=1,
            to=100,
            increment=5,
            textvariable=self._var_top_k,
            width=6,
        )
        self._spin_top_k.pack(side=tk.LEFT, padx=(0, 12))

        self._btn_padrao = ttk.Button(
            quadro_parametros,
            text="Padrão",
            command=self._restaurar_parametros_padrao,
        )
        self._btn_padrao.pack(side=tk.LEFT)

        # --- Bloco 2: Ação e Progresso ---
        quadro_acoes = ttk.Frame(quadro_principal)
        quadro_acoes.pack(fill=tk.X, pady=(0, 12))

        self._btn_executar = ttk.Button(
            quadro_acoes,
            text="Processar e Salvar JSON em Downloads",
            command=self._iniciar_processamento,
        )
        self._btn_executar.pack(side=tk.LEFT)

        self._barra_progresso = ttk.Progressbar(quadro_acoes, mode="indeterminate", length=180)
        self._barra_progresso.pack(side=tk.RIGHT)

        # --- Bloco 3: Visualização do JSON e Revisão Interativa ---
        painel_resultados = ttk.PanedWindow(quadro_principal, orient=tk.HORIZONTAL)
        painel_resultados.pack(fill=tk.BOTH, expand=True)

        quadro_resultado = ttk.LabelFrame(
            painel_resultados, text="JSON Extraído (Pré-visualização)", padding=10
        )
        painel_resultados.add(quadro_resultado, weight=1)

        self._area_json = scrolledtext.ScrolledText(
            quadro_resultado,
            wrap=tk.WORD,
            font=("Consolas", 10),
            state=tk.DISABLED,
        )
        self._area_json.pack(fill=tk.BOTH, expand=True)

        quadro_revisao = ttk.LabelFrame(
            painel_resultados, text="Revisão das Frases da IA (✓ Manter / ✕ Retirar)", padding=10
        )
        painel_resultados.add(quadro_revisao, weight=1)

        barra_campo = ttk.Frame(quadro_revisao)
        barra_campo.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(barra_campo, text="Campo:").pack(side=tk.LEFT, padx=(0, 6))
        self._combo_campo_revisao = ttk.Combobox(
            barra_campo,
            textvariable=self._var_campo_revisao,
            values=[],
            state="disabled",
            width=22,
        )
        self._combo_campo_revisao.pack(side=tk.LEFT)
        self._combo_campo_revisao.bind("<<ComboboxSelected>>", self._ao_selecionar_campo_revisao)

        ttk.Label(
            quadro_revisao,
            textvariable=self._var_resumo_revisao,
            foreground="#444444",
            wraplength=460,
            justify=tk.LEFT,
        ).pack(fill=tk.X, pady=(0, 8))

        quadro_lista_scroll = ttk.Frame(quadro_revisao)
        quadro_lista_scroll.pack(fill=tk.BOTH, expand=True)

        self._canvas_revisao = tk.Canvas(quadro_lista_scroll, highlightthickness=0)
        self._scroll_revisao = ttk.Scrollbar(
            quadro_lista_scroll, orient=tk.VERTICAL, command=self._canvas_revisao.yview
        )
        self._frame_frases = ttk.Frame(self._canvas_revisao)

        self._id_janela_frases = self._canvas_revisao.create_window(
            (0, 0), window=self._frame_frases, anchor=tk.NW
        )
        self._canvas_revisao.configure(yscrollcommand=self._scroll_revisao.set)

        self._canvas_revisao.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._scroll_revisao.pack(side=tk.RIGHT, fill=tk.Y)

        self._frame_frases.bind("<Configure>", self._ajustar_regiao_scroll)
        self._canvas_revisao.bind("<Configure>", self._ajustar_largura_lista_frases)
        self._canvas_revisao.bind("<Enter>", self._vincular_scroll_mouse)
        self._canvas_revisao.bind("<Leave>", self._desvincular_scroll_mouse)

        quadro_adicionar_frase = ttk.Frame(quadro_revisao)
        quadro_adicionar_frase.pack(fill=tk.X, pady=(10, 6))

        ttk.Label(quadro_adicionar_frase, text="Nova frase:").pack(side=tk.LEFT, padx=(0, 6))
        self._entry_nova_frase = ttk.Entry(
            quadro_adicionar_frase,
            textvariable=self._var_nova_frase,
            state=tk.DISABLED,
        )
        self._entry_nova_frase.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self._entry_nova_frase.bind("<Return>", lambda _e: self._adicionar_nova_frase())

        self._btn_adicionar_frase = ttk.Button(
            quadro_adicionar_frase,
            text="+ Adicionar",
            command=self._adicionar_nova_frase,
            state=tk.DISABLED,
        )
        self._btn_adicionar_frase.pack(side=tk.LEFT)

        quadro_salvar_revisao = ttk.Frame(quadro_revisao)
        quadro_salvar_revisao.pack(fill=tk.X, pady=(4, 0))

        self._btn_salvar_revisao = ttk.Button(
            quadro_salvar_revisao,
            text="Salvar Revisão e Registrar Alterações",
            command=self._salvar_revisao_atual,
            state=tk.DISABLED,
        )
        self._btn_salvar_revisao.pack(fill=tk.X)

        barra_status = ttk.Label(
            quadro_principal,
            textvariable=self._var_status,
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=(6, 4),
        )
        barra_status.pack(fill=tk.X, pady=(10, 0))

    def _preencher_valores_iniciais(self) -> None:
        """Define as seleções padrão nos menus suspensos."""
        rotulos = list(self._mapa_rotulo_para_tipo.keys())
        if rotulos:
            self._var_tipo_doc.set(rotulos[0])

        modelos = obter_modelos_disponiveis()
        self._combo_modelo["values"] = modelos
        if modelos:
            self._var_modelo.set(modelos[0])
            self._var_status.set(f"{len(modelos)} modelo(s) Gemini carregado(s).")

    def _adicionar_arquivos(self) -> None:
        caminhos = filedialog.askopenfilenames(
            title="Selecione os documentos de referência",
            filetypes=[
                ("Documentos Suportados", "*.docx *.pdf"),
                ("Documentos Word (*.docx)", "*.docx"),
                ("Documentos PDF (*.pdf)", "*.pdf"),
            ],
            initialdir=str(obter_pasta_downloads()),
        )
        if not caminhos:
            return

        adicionados = 0
        for caminho_str in caminhos:
            caminho = Path(caminho_str)
            if caminho not in self._caminhos_arquivos:
                self._caminhos_arquivos.append(caminho)
                self._lista_arquivos.insert(tk.END, caminho.name)
                adicionados += 1

        total = len(self._caminhos_arquivos)
        self._var_status.set(f"{adicionados} arquivo(s) adicionado(s). Total na lista: {total}.")

    def _limpar_arquivos(self) -> None:
        self._caminhos_arquivos.clear()
        self._lista_arquivos.delete(0, tk.END)
        self._var_status.set("Lista de documentos limpa.")

    def _restaurar_parametros_padrao(self) -> None:
        self._var_temperatura.set(TEMPERATURA_PADRAO)
        self._var_top_p.set(TOP_P_PADRAO)
        self._var_top_k.set(TOP_K_PADRAO)
        self._var_status.set("Parâmetros de geração restaurados para o padrão.")

    def _alternar_estado_controles(self, processando: bool) -> None:
        estado_botao = tk.DISABLED if processando else tk.NORMAL
        estado_combo = "disabled" if processando else "readonly"

        self._btn_executar.config(state=estado_botao)
        self._btn_adicionar.config(state=estado_botao)
        self._btn_limpar.config(state=estado_botao)
        self._btn_padrao.config(state=estado_botao)
        self._spin_temperatura.config(state=estado_botao)
        self._spin_top_p.config(state=estado_botao)
        self._spin_top_k.config(state=estado_botao)
        self._combo_tipo_doc.config(state=estado_combo)
        self._combo_modelo.config(state=estado_combo)

        if processando:
            self._barra_progresso.start(12)
            self._alternar_estado_controles_revisao(habilitado=False)
        else:
            self._barra_progresso.stop()
            self._alternar_estado_controles_revisao(habilitado=self._sessao_revisao is not None)

    def _alternar_estado_controles_revisao(self, habilitado: bool) -> None:
        estado = tk.NORMAL if habilitado else tk.DISABLED
        self._entry_nova_frase.config(state=estado)
        self._btn_adicionar_frase.config(state=estado)
        self._btn_salvar_revisao.config(state=estado)

        if habilitado and self._sessao_revisao and self._sessao_revisao.campos_disponiveis:
            self._combo_campo_revisao.config(state="readonly")
        else:
            self._combo_campo_revisao.config(state="disabled")

    def _ajustar_regiao_scroll(self, _evento: tk.Event | None = None) -> None:
        self._canvas_revisao.configure(scrollregion=self._canvas_revisao.bbox("all"))

    def _ajustar_largura_lista_frases(self, evento: tk.Event) -> None:
        self._canvas_revisao.itemconfigure(self._id_janela_frases, width=evento.width)

    def _vincular_scroll_mouse(self, _evento: tk.Event | None = None) -> None:
        self._canvas_revisao.bind_all("<MouseWheel>", self._rolar_lista_frases)
        self._canvas_revisao.bind_all("<Button-4>", self._rolar_lista_frases)
        self._canvas_revisao.bind_all("<Button-5>", self._rolar_lista_frases)

    def _desvincular_scroll_mouse(self, _evento: tk.Event | None = None) -> None:
        self._canvas_revisao.unbind_all("<MouseWheel>")
        self._canvas_revisao.unbind_all("<Button-4>")
        self._canvas_revisao.unbind_all("<Button-5>")

    def _rolar_lista_frases(self, evento: tk.Event) -> None:
        if getattr(evento, "num", None) == 4:
            self._canvas_revisao.yview_scroll(-1, "units")
        elif getattr(evento, "num", None) == 5:
            self._canvas_revisao.yview_scroll(1, "units")
        elif getattr(evento, "delta", 0):
            passo = -1 if evento.delta > 0 else 1
            self._canvas_revisao.yview_scroll(passo, "units")

    def _limpar_painel_revisao(self) -> None:
        for widget in self._frame_frases.winfo_children():
            widget.destroy()
        self._var_campo_revisao.set("")
        self._combo_campo_revisao["values"] = []
        self._var_nova_frase.set("")
        self._var_resumo_revisao.set(
            "Processe um documento para revisar as frases geradas pela IA."
        )

    def _ao_selecionar_campo_revisao(self, _evento: tk.Event | None = None) -> None:
        if not self._sessao_revisao:
            return
        campo = self._var_campo_revisao.get()
        if campo:
            self._sessao_revisao.definir_campo_ativo(campo)
            self._renderizar_lista_revisao()

    def _renderizar_lista_revisao(self) -> None:
        for widget in self._frame_frases.winfo_children():
            widget.destroy()

        if not self._sessao_revisao:
            return

        itens = self._sessao_revisao.obter_itens()
        if not itens:
            ttk.Label(
                self._frame_frases,
                text="Nenhuma frase listada neste campo. Você pode adicionar uma frase abaixo.",
                foreground="#666666",
                wraplength=420,
            ).pack(anchor=tk.W, padx=4, pady=8)
            self._atualizar_visualizacao_revisao()
            return

        for idx, item in enumerate(itens):
            linha = ttk.Frame(self._frame_frases, padding=(2, 4))
            linha.pack(fill=tk.X, expand=True)

            btn_manter = tk.Button(
                linha,
                text="✓",
                width=3,
                relief=tk.SOLID if item.mantida else tk.RAISED,
                bd=1,
                bg="#2e7d32" if item.mantida else "#e0e0e0",
                fg="white" if item.mantida else "#333333",
                activebackground="#1b5e20",
                activeforeground="white",
                command=lambda i=idx: self._marcar_frase(i, True),
            )
            btn_manter.pack(side=tk.LEFT, padx=(0, 3), anchor=tk.N)

            btn_retirar = tk.Button(
                linha,
                text="✕",
                width=3,
                relief=tk.SOLID if not item.mantida else tk.RAISED,
                bd=1,
                bg="#c62828" if not item.mantida else "#e0e0e0",
                fg="white" if not item.mantida else "#333333",
                activebackground="#8e0000",
                activeforeground="white",
                command=lambda i=idx: self._marcar_frase(i, False),
            )
            btn_retirar.pack(side=tk.LEFT, padx=(0, 8), anchor=tk.N)

            prefixo = "[+]" if item.origem == "usuario" else "[IA]"
            cor_texto = "#888888" if not item.mantida else (
                "#0d47a1" if item.origem == "usuario" else "#111111"
            )
            fonte_texto = self._fonte_normal if item.mantida else self._fonte_removida

            lbl_frase = tk.Label(
                linha,
                text=f"{prefixo} {item.texto}",
                anchor=tk.W,
                justify=tk.LEFT,
                wraplength=360,
                fg=cor_texto,
                font=fonte_texto,
            )
            lbl_frase.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self._atualizar_visualizacao_revisao()

    def _marcar_frase(self, indice: int, mantida: bool) -> None:
        if not self._sessao_revisao:
            return
        self._sessao_revisao.definir_decisao(indice, mantida)
        self._renderizar_lista_revisao()

    def _adicionar_nova_frase(self) -> None:
        if not self._sessao_revisao:
            return

        nova_frase = self._var_nova_frase.get().strip()
        if not nova_frase:
            messagebox.showwarning("Atenção", "Digite uma frase antes de clicar em '+ Adicionar'.")
            return

        self._sessao_revisao.adicionar_frase(nova_frase)
        self._var_nova_frase.set("")

        self._combo_campo_revisao["values"] = self._sessao_revisao.campos_disponiveis
        self._var_campo_revisao.set(self._sessao_revisao.campo_ativo)
        self._alternar_estado_controles_revisao(habilitado=True)
        self._renderizar_lista_revisao()
        self._var_status.set(f'Frase adicionada ao campo "{self._sessao_revisao.campo_ativo}".')

    def _atualizar_visualizacao_revisao(self) -> None:
        if not self._sessao_revisao:
            return

        json_revisado = self._sessao_revisao.gerar_json_revisado()
        texto_formatado = json.dumps(json_revisado, indent=2, ensure_ascii=False)
        self._exibir_json_na_tela(texto_formatado)

        cont = self._sessao_revisao.obter_contadores()
        self._var_resumo_revisao.set(
            f"Mantidas da IA: {cont['mantidas_ia']}  |  "
            f"Retiradas: {cont['removidas_ia']}  |  "
            f"Adicionadas: {cont['adicionadas']}  |  "
            f"Total no JSON: {cont['total_final']}"
        )

    def _salvar_revisao_atual(self) -> None:
        if not self._sessao_revisao:
            return

        try:
            caminho_revisado, caminho_historico = salvar_revisao_e_historico(self._sessao_revisao)
            resumo = self._sessao_revisao.gerar_resumo_legivel()
        except Exception as erro:
            messagebox.showerror("Erro ao Salvar Revisão", str(erro))
            return

        self._var_status.set(f"Revisão salva em: {caminho_revisado}")
        messagebox.showinfo(
            "Revisão Salva com Sucesso",
            f"JSON revisado salvo em:\n{caminho_revisado}\n\n"
            f"Histórico com resposta original da IA e alterações salvo em:\n{caminho_historico}\n\n"
            f"Resumo registrado:\n{resumo}",
        )

    def _exibir_json_na_tela(self, texto_json: str) -> None:
        self._area_json.config(state=tk.NORMAL)
        self._area_json.delete("1.0", tk.END)
        self._area_json.insert(tk.END, texto_json)
        self._area_json.config(state=tk.DISABLED)

    def _iniciar_processamento(self) -> None:
        rotulo_doc = self._var_tipo_doc.get()
        modelo = self._var_modelo.get()

        if not modelo:
            messagebox.showwarning(
                "Atenção",
                "Selecione um modelo Gemini antes de continuar.",
            )
            return

        if not self._caminhos_arquivos:
            messagebox.showwarning(
                "Atenção",
                "Adicione ao menos um arquivo (.docx ou .pdf) antes de continuar.",
            )
            return

        tipo_documento = self._mapa_rotulo_para_tipo.get(rotulo_doc)
        if not tipo_documento:
            messagebox.showerror("Erro", "Tipo de documento inválido.")
            return

        try:
            temperatura = float(self._var_temperatura.get())
            top_p = float(self._var_top_p.get())
            top_k = int(self._var_top_k.get())
        except (tk.TclError, ValueError):
            messagebox.showerror(
                "Erro",
                "Valores inválidos para Temperatura, Top-P ou Top-K.",
            )
            return

        self._sessao_revisao = None
        self._limpar_painel_revisao()
        self._alternar_estado_controles(processando=True)
        self._exibir_json_na_tela("")
        self._var_status.set(
            f"Iniciando extração de texto de {len(self._caminhos_arquivos)} documento(s)..."
        )

        thread = threading.Thread(
            target=self._executar_pipeline,
            args=(
                tipo_documento,
                modelo,
                list(self._caminhos_arquivos),
                temperatura,
                top_p,
                top_k,
            ),
            daemon=True,
        )
        thread.start()

    def _executar_pipeline(
        self,
        tipo_documento: TipoDocumento,
        modelo: str,
        caminhos_arquivos: list[Path],
        temperatura: float,
        top_p: float,
        top_k: int,
    ) -> None:
        """Executa o fluxo completo em segundo plano: leitura -> prompt -> Gemini -> salvamento."""
        try:
            self.after(
                0,
                self._var_status.set,
                f"Extraindo texto de {len(caminhos_arquivos)} documento(s)...",
            )
            texto_documento = extrair_textos_multiplos_documentos(caminhos_arquivos)

            prompt_final = montar_prompt_extracao(texto_documento, tipo_documento)

            self.after(
                0,
                self._var_status.set,
                f"Processando com '{modelo}' no Google Gemini (aguarde)...",
            )
            dados_extraidos = consultar_gemini(
                prompt_completo=prompt_final,
                modelo=modelo,
                temperatura=temperatura,
                top_k=top_k,
                top_p=top_p,
            )

            caminho_json_salvo = salvar_resultado_json(
                dados_extraidos,
                tipo_documento.name.lower(),
            )
            metadados_execucao = {
                "tipo_documento": tipo_documento.name.lower(),
                "modelo": modelo,
                "temperatura": temperatura,
                "top_p": top_p,
                "top_k": top_k,
                "documentos_referencia": [c.name for c in caminhos_arquivos],
            }

            self.after(
                0,
                self._finalizar_com_sucesso,
                dados_extraidos,
                caminho_json_salvo,
                metadados_execucao,
            )

        except Exception as erro:
            self.after(0, self._finalizar_com_erro, str(erro))

    def _finalizar_com_sucesso(
        self,
        dados_extraidos: dict,
        caminho_salvo: Path,
        metadados_execucao: dict,
    ) -> None:
        self._sessao_revisao = SessaoRevisao(
            resposta_original_ia=dados_extraidos,
            tipo_documento=metadados_execucao["tipo_documento"],
            modelo=metadados_execucao["modelo"],
            temperatura=metadados_execucao["temperatura"],
            top_p=metadados_execucao["top_p"],
            top_k=metadados_execucao["top_k"],
            documentos_referencia=metadados_execucao["documentos_referencia"],
            caminho_json_original=caminho_salvo,
        )

        self._combo_campo_revisao["values"] = self._sessao_revisao.campos_disponiveis
        self._var_campo_revisao.set(self._sessao_revisao.campo_ativo)

        self._alternar_estado_controles(processando=False)
        self._renderizar_lista_revisao()
        self._var_status.set(
            f"Concluído! Original salvo em {caminho_salvo.name}. Revise as frases ao lado e salve."
        )
        messagebox.showinfo(
            "Extração Concluída",
            f"A resposta original da IA foi salva em:\n\n{caminho_salvo}\n\n"
            "Agora você pode usar ✓ / ✕ ao lado de cada frase, adicionar novas frases "
            "e clicar em 'Salvar Revisão e Registrar Alterações'.",
        )

    def _finalizar_com_erro(self, mensagem_erro: str) -> None:
        self._alternar_estado_controles(processando=False)
        self._var_status.set("Falha durante o processamento.")
        messagebox.showerror("Erro na Extração", mensagem_erro)


def main() -> None:
    app = AplicacaoAuditoria()
    app.mainloop()


if __name__ == "__main__":
    main()