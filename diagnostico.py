import pyogrio
import geopandas as gpd
import pandas as pd

# Dicionário com os nomes das propriedades e os arquivos KMZ correspondentes
arquivos = {
    "Toshimori": "AcaoMacacu_Toshimori_PlanoContingencia.kmz",
    "Desempenho": "AcaoMacacu_Desempenho_PlanoContingencia.kmz",
    "Barnabe": "AcaoMacacu_Barnabe_PlanoContingencia.kmz",
}

linhas_schema = []

# Loop para ler cada arquivo e extrair as informações de cada camada
for fazenda, caminho in arquivos.items():
    camadas = pyogrio.list_layers(caminho)  # Lista todas as subcamadas do KMZ
    
    for nome_camada, tipo_geom in camadas:
        # Lê os dados espaciais da camada específica
        gdf = gpd.read_file(caminho, layer=nome_camada)
        
        # Pega o nome de todas as colunas, exceto a da geometria
        colunas = [c for c in gdf.columns if c != "geometry"]
        
        # Salva as informações na nossa lista
        linhas_schema.append({
            "fazenda": fazenda,
            "camada": nome_camada,
            "tipo_geometria": tipo_geom,
            "n_feicoes": len(gdf),
            "colunas": ", ".join(colunas),
        })
        
        # Imprime no terminal para você ir acompanhando em tempo real
        print(f"[{fazenda}] {nome_camada} ({tipo_geom}, {len(gdf)} feições)")
        print(f"   colunas: {colunas}\n")

# Transforma tudo em uma tabela (DataFrame) e salva como CSV
schema_df = pd.DataFrame(linhas_schema)
schema_df.to_csv("schema_camadas_kmz.csv", index=False, encoding="utf-8-sig")

print("Tudo certo! Schema salvo no arquivo schema_camadas_kmz.csv")