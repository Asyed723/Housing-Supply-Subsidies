#Houston Shape Files

#Libraries
import requests
import geopandas as gpd
import os
import zipfile
from pathlib import Path

#Config
year=2024

state='48'
houston_place='35000'

base_folder=Path('data/geography')

city_folder=base_folder/'houston_city'
tract_folder=base_folder/'houston_tracts'

city_folder.mkdir(parents=True, exist_ok=True)
tract_folder.mkdir(parents=True, exist_ok=True)

#Download
def download_shapefile(url,out_folder):
    zip_path=out_folder/'download.zip'
    print(f'Downloading: {url}')
    response=requests.get(url, timeout=120)
    response.raise_for_status()
    with open (zip_path,'wb') as file:
        file.write(response.content)
    with zipfile.ZipFile(zip_path,'r') as zip_ref:
        zip_ref.extractall(out_folder)
    zip_path.unlink()
    print('Download and Extraction is Complete')

#Download Texas Boundaries
place_url=(f'https://www2.census.gov/geo/tiger/'
           f'TIGER{year}/PLACE/tl_{year}_{state}_place.zip')

download_shapefile(place_url, city_folder)

#Extract Houston Boundary
place_file=city_folder/f'tl_{year}_{state}_place.shp'
places=gpd.read_file(place_file)

houston=places[places['PLACEFP']==houston_place].copy()

if houston.empty:
    raise ValueError('Houston city boundary not found.')

#Save Boundary
houston.to_file(city_folder/'houston_city.shp')

print('Houston city boundary saved')

#Download Texas Census Tracts
tract_url=(
    f"https://www2.census.gov/geo/tiger/"
    f"TIGER{year}/TRACT/tl_{year}_{state}_tract.zip"
)

download_shapefile(tract_url,tract_folder)

#Select Tracts In Houston
tract_file=tract_folder/f'tl_{year}_{state}_tract.shp'
tracts=gpd.read_file(tract_file)

tracts=tracts.to_crs(houston.crs)

houston_geometry=houston.geometry.union_all()

houston_tracts=tracts[tracts.geometry.intersects(houston_geometry)].copy()

#Save selected tracts
houston_tracts.to_file(tract_folder/"houston_tracts.shp")

print("Houston census tracts saved.")

#summary
print("\nDOWNLOAD COMPLETE")

print(f"Houston boundary: {len(houston)} feature")
print(f"Census tracts intersecting Houston: {len(houston_tracts)}")

print("\nFiles saved in:")
print(base_folder.resolve())