import geopandas as gpd
import pandas as pd
import pyogrio
import os
import zipfile
from shapely.validation import make_valid
import warnings

warnings.filterwarnings('ignore')

CRS_METRICO = "EPSG:31983" 

arquivos = {
    "Toshimori": "AcaoMacacu_Toshimori_PlanoContingencia.kmz",
    "Desempenho": "AcaoMacacu_Desempenho_PlanoContingencia.kmz",
    "Barnabe": "AcaoMacacu_Barnabe_PlanoContingencia.kmz",
}

print("Lendo e reprojetando os arquivos KMZ...")
registros = []

for fazenda, caminho in arquivos.items():
    camadas = pyogrio.list_layers(caminho)
    for nome_camada, tipo_geom in camadas:
        # Lê usando pyogrio
        gdf = gpd.read_file(caminho, layer=nome_camada, engine="pyogrio")
        if gdf.empty: continue

        gdf = gdf.set_crs("EPSG:4326", allow_override=True).to_crs(CRS_METRICO)
        nome_limpo = nome_camada.replace(" (#2)", "").replace(":", "").strip()

        gdf["Fazenda"] = fazenda
        gdf["Camada"] = nome_limpo
        gdf["tipo_geom_original"] = tipo_geom
        
        for c in ["id", "Name", "geometry"]:
            if c not in gdf.columns: gdf[c] = None
                
        registros.append(gdf[["Fazenda", "Camada", "tipo_geom_original", "id", "Name", "geometry"]])

mestre = pd.concat(registros, ignore_index=True)
mestre = gpd.GeoDataFrame(mestre, geometry="geometry", crs=CRS_METRICO)
mestre["geometry"] = mestre["geometry"].apply(lambda g: make_valid(g) if g is not None and not g.is_valid else g)
mestre = mestre[mestre.geometry.notna() & ~mestre.geometry.is_empty].copy()

# --- NUMERAÇÃO INTELIGENTE (Trechos e Lotes) ---
mestre['seq'] = mestre.groupby(['Fazenda', 'Camada']).cumcount() + 1
mestre['Elemento'] = mestre.apply(
    lambda row: f"{row['Camada']} (Trecho {row['seq']})" if 'Line' in row['tipo_geom_original'] else f"{row['Camada']} (Lote {row['seq']})", 
    axis=1
)

print("Carregando Unidades de Conservação...")
ucs = gpd.read_file("ucs.gpkg", layer="ucs", engine="pyogrio").to_crs(CRS_METRICO)
ucs_reduzido = ucs[["nome_uc", "categoria", "esfera", "geometry"]].copy()

# --- O PULO DO GATO PARA DEIXAR RÁPIDO ---
print("Filtrando UCs da região para acelerar o cálculo...")
# Cria uma "caixa" de 30 km ao redor das fazendas combinadas
area_interesse = mestre.unary_union.buffer(30000) 
# Mantém apenas as UCs que estão dentro dessa área
ucs_reduzido = ucs_reduzido[ucs_reduzido.intersects(area_interesse)].copy()
# ----------------------------------------

print("Calculando cruzamento direto...")
dentro_uc = gpd.sjoin(mestre, ucs_reduzido, predicate="intersects", how="left")
dentro_uc_flag = (
    dentro_uc.groupby(["Fazenda", "Elemento"])["nome_uc"]
    .apply(lambda s: s.dropna().unique().tolist())
    .reset_index()
    .rename(columns={"nome_uc": "UC_Sobreposta"})
)

print("Calculando distâncias para UCs do entorno...")
proxima_uc = gpd.sjoin_nearest(mestre, ucs_reduzido, distance_col="dist_m")
proxima_uc = proxima_uc.rename(columns={
    "nome_uc": "UC_Mais_Proxima",
    "categoria": "Categoria_UC",
    "esfera": "Esfera_UC"
})
proxima_uc = proxima_uc[~proxima_uc.index.duplicated(keep='first')]

print("Organizando saídas limpas...")
tabela_final = proxima_uc.merge(dentro_uc_flag, on=["Fazenda", "Elemento"], how="left")
tabela_final["UC_Sobreposta"] = tabela_final["UC_Sobreposta"].apply(
    lambda x: ", ".join(x) if isinstance(x, list) and len(x) > 0 else "Nenhuma"
)
tabela_final["Distancia (km)"] = (tabela_final["dist_m"] / 1000).round(2)
tabela_final["Localizacao"] = tabela_final.apply(
    lambda row: "Dentro da UC" if row["UC_Sobreposta"] != "Nenhuma" else f"Entorno ({row['Distancia (km)']} km)", 
    axis=1
)

# 1. EXPORTANDO O CSV LIMPO
colunas_csv = [
    "Fazenda", "Camada", "Elemento", "Localizacao", 
    "UC_Sobreposta", "UC_Mais_Proxima", "Categoria_UC", "Esfera_UC", "Distancia (km)"
]
tabela_final[colunas_csv].to_csv("Relatorio_UCs_Macacu_Limpo.csv", index=False, encoding="utf-8-sig")

print("Gerando arquivos KMZ...")
# 2. EXPORTANDO OS KMZ ESTRUTURADOS USANDO APENAS PYOGRIO
gdf_final_kmz = gpd.GeoDataFrame(tabela_final, geometry="geometry", crs=CRS_METRICO).to_crs("EPSG:4326")
gdf_final_kmz = gdf_final_kmz.drop(columns=["tipo_geom_original", "id", "Name", "seq", "dist_m"])

for fazenda in arquivos.keys():
    dados_fazenda = gdf_final_kmz[gdf_final_kmz['Fazenda'] == fazenda]
    if dados_fazenda.empty:
        continue
        
    kml_filename = f"AcaoMacacu_{fazenda}_UCs.kml"
    kmz_filename = f"AcaoMacacu_{fazenda}_UCs.kmz"
    
    if os.path.exists(kml_filename): os.remove(kml_filename)
    
    # Salva camada por camada para criar as "pastinhas" igual na sua imagem
    for i, camada in enumerate(dados_fazenda['Camada'].unique()):
        dados_camada = dados_fazenda[dados_fazenda['Camada'] == camada]
        # O modo 'a' (append) anexa a camada na pastinha, o 'w' cria o arquivo
        modo = 'w' if i == 0 else 'a'
        dados_camada.to_file(kml_filename, driver='KML', layer=camada, engine='pyogrio', mode=modo)
        
    # Converte o KML para KMZ (arquivo zipado)
    with zipfile.ZipFile(kmz_filename, 'w', zipfile.ZIP_DEFLATED) as zipf:
        zipf.write(kml_filename)
    os.remove(kml_filename)

print("Concluído! CSV Limpo e KMZs estruturados gerados com sucesso.")