"""Interface web (Streamlit) do extrator de documentos de auditoria."""

from datetime import datetime
import json
from pathlib import Path
import tempfile

import streamlit as st

from banco_dados import salvar_revisao_no_banco
from cliente_gemini import consultar_gemini
from config import (
    MODELO_FIXO,
    TEMPERATURA_PADRAO,
    TOP_K_PADRAO,
    TOP_P_PADRAO,
)
from leitor_documentos import extrair_textos_multiplos_documentos
from prompts import TipoDocumento, listar_tipos_disponiveis, montar_prompt_extracao
from revisao_json import SessaoRevisao

st.set_page_config(
    page_title="Extrator de Documentos de Auditoria",
    layout="wide",
)

st.title("Extrator de Documentos de Auditoria")
st.caption(f"Modelo: {MODELO_FIXO}")

# Mapeia rótulos amigáveis para o Enum TipoDocumento
mapa_rotulo_para_tipo: dict[str, TipoDocumento] = {
    tipo.value: tipo for tipo in listar_tipos_disponiveis()
}

# --- Bloco 1: Entrada de Dados ---
with st.container(border=True):
    rotulo_selecionado = st.selectbox(
        "Tipo de Documento:",
        options=list(mapa_rotulo_para_tipo.keys()),
    )

    arquivos_enviados = st.file_uploader(
        "Documentos de referência (.docx ou .pdf):",
        type=["docx", "pdf"],
        accept_multiple_files=True,
    )

    processar = st.button(
        "Processar Documentos",
        type="primary",
        disabled=not arquivos_enviados,
    )

if processar and arquivos_enviados:
    tipo_documento = mapa_rotulo_para_tipo[rotulo_selecionado]

    with st.spinner("Extraindo texto e analisando documentos com a IA..."):
        try:
            with tempfile.TemporaryDirectory() as pasta_temp:
                caminhos_temp: list[Path] = []
                for arquivo in arquivos_enviados:
                    caminho_destino = Path(pasta_temp) / arquivo.name
                    caminho_destino.write_bytes(arquivo.getvalue())
                    caminhos_temp.append(caminho_destino)

                texto_documento = extrair_textos_multiplos_documentos(caminhos_temp)
                prompt_final = montar_prompt_extracao(texto_documento, tipo_documento)
                caminhos_pdfs = [c for c in caminhos_temp if c.suffix.lower() == ".pdf"]

                dados_extraidos = consultar_gemini(
                    prompt_completo=prompt_final,
                    modelo=MODELO_FIXO,
                    temperatura=TEMPERATURA_PADRAO,
                    top_k=TOP_K_PADRAO,
                    top_p=TOP_P_PADRAO,
                    caminhos_pdfs=caminhos_pdfs,
                )

            st.session_state["sessao_revisao"] = SessaoRevisao(
                resposta_original_ia=dados_extraidos,
                tipo_documento=tipo_documento.name.lower(),
                modelo=MODELO_FIXO,
                temperatura=TEMPERATURA_PADRAO,
                top_p=TOP_P_PADRAO,
                top_k=TOP_K_PADRAO,
                documentos_referencia=[a.name for a in arquivos_enviados],
            )
            st.success("Extração concluída! Revise as frases abaixo ou baixe o JSON.")
        except Exception as erro:
            st.error(f"Erro na extração: {erro}")

# --- Bloco 2: Visualização e Revisão Lado a Lado ---
sessao: SessaoRevisao | None = st.session_state.get("sessao_revisao")

if sessao is not None:
    col_json, col_revisao = st.columns(2, gap="large")

    with col_revisao:
        st.subheader("Revisão das Frases da IA")

        if sessao.campos_disponiveis:
            campo_escolhido = st.selectbox(
                "Campo em revisão:",
                options=sessao.campos_disponiveis,
                index=sessao.campos_disponiveis.index(sessao.campo_ativo),
            )
            if campo_escolhido != sessao.campo_ativo:
                sessao.definir_campo_ativo(campo_escolhido)

        cont = sessao.obter_contadores()
        st.caption(
            f"Mantidas da IA: {cont['mantidas_ia']} | "
            f"Retiradas: {cont['removidas_ia']} | "
            f"Adicionadas: {cont['adicionadas']} | "
            f"Total no JSON: {cont['total_final']}"
        )

        itens = sessao.obter_itens()
        if not itens:
            st.info("Nenhuma frase listada neste campo. Você pode adicionar uma frase abaixo.")
        else:
            for idx, item in enumerate(itens):
                c1, c2, c3 = st.columns([0.1, 0.1, 0.8])
                with c1:
                    if st.button(
                        "✓",
                        key=f"manter_{sessao.campo_ativo}_{idx}",
                        type="primary" if item.mantida else "secondary",
                        help="Manter frase",
                    ):
                        sessao.definir_decisao(idx, True)
                        st.rerun()
                with c2:
                    if st.button(
                        "✕",
                        key=f"retirar_{sessao.campo_ativo}_{idx}",
                        type="primary" if not item.mantida else "secondary",
                        help="Retirar frase",
                    ):
                        sessao.definir_decisao(idx, False)
                        st.rerun()
                with c3:
                    prefixo = "**[+]**" if item.origem == "usuario" else "**[IA]**"
                    texto_exibido = f"{prefixo} {item.texto}"
                    if not item.mantida:
                        st.markdown(f"~~{texto_exibido}~~")
                    else:
                        st.markdown(texto_exibido)

        st.divider()
        with st.form("form_nova_frase", clear_on_submit=True):
            nova_frase = st.text_input("Adicionar nova frase:")
            if st.form_submit_button("+ Adicionar"):
                if nova_frase.strip():
                    sessao.adicionar_frase(nova_frase.strip())
                    st.rerun()
                else:
                    st.warning("Digite uma frase antes de adicionar.")

    with col_json:
        st.subheader("JSON Extraído (Pré-visualização)")
        json_revisado = sessao.gerar_json_revisado()
        texto_json_revisado = json.dumps(json_revisado, indent=2, ensure_ascii=False)
        st.code(texto_json_revisado, language="json")

        carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
        nome_base = sessao.tipo_documento or "resultado"

        col_b1, col_b2 = st.columns(2)
        with col_b1:
            st.download_button(
                label="Baixar JSON Revisado",
                data=texto_json_revisado.encode("utf-8"),
                file_name=f"{nome_base}_{carimbo}_revisado.json",
                mime="application/json",
                type="primary",
                use_container_width=True,
            )
        with col_b2:
            registro_completo = json.dumps(
                sessao.gerar_registro_completo(), indent=2, ensure_ascii=False
            )
            st.download_button(
                label="Baixar Histórico de Alterações",
                data=registro_completo.encode("utf-8"),
                file_name=f"{nome_base}_{carimbo}_historico.json",
                mime="application/json",
                use_container_width=True,
            )

        st.divider()
        if st.button("Salvar Revisão no Banco de Dados", type="primary", use_container_width=True):
            try:
                salvar_revisao_no_banco(sessao.gerar_registro_completo())
                st.success("Revisão salva no banco de dados com sucesso!")
            except Exception as erro:
                st.error(f"Erro ao salvar no banco: {erro}")